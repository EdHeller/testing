; The real-mode DOS stub of an APE file whose header DOS reads as an MZ program (see docs/DOS_IN_APE.md).
; It runs the DOS program (a DJGPP .exe with CWSDSTUB.EXE in front) that is carried inside the same file: it copies it to a temporary file,
; runs it with the command line it was given, deletes the file and exits with the program's exit code. 8086 code, no byte 0x27 (the shell string
; must not be closed by it). Build: nasm -f bin apestub.asm -o apestub.bin  (the builder patches payoff and paysize and checks for 0x27).
; The temporary file goes to the directory that TMP or TEMP names, else the directory of the file itself.
        bits 16
        org 0
        dw 0                    ; the zero relocations of the header patch this word
start:  jmp short main          ; the header's e_ip is 2
payoff: dd 0                    ; file offset of the DOS program   (patched by the builder)
paysize: dd 0                   ; its size                         (patched by the builder)
BUF     equ 0x4000
BUFSZ   equ 0x4000

main:   cli
        mov ax, cs
        mov ss, ax
        mov sp, 0xf000
        sti
        mov ds, ax
        mov [psp], es
        mov bx, es
        sub ax, bx
        add ax, 0x1000          ; keep 64 KB from the module start, give the rest back
        mov bx, ax
        mov ah, 0x4a
        int 0x21
        mov byte [step], 1
        jc fail

        ; find the environment: TMP= or TEMP= and, after the strings, the path of this file
        mov es, [psp]
        mov es, [es:0x2c]
        xor di, di
        mov word [tmp], 0
nextv:  cmp byte [es:di], 0
        je envend
        cmp word [es:di], 0x4d54        ; "TM"
        jne tryte
        cmp word [es:di+2], 0x3d50      ; "P="
        jne skipv
        lea ax, [di+4]
        mov [tmp], ax
        jmp short skipv
tryte:  cmp word [es:di], 0x4554        ; "TE"
        jne skipv
        cmp word [es:di+2], 0x504d      ; "MP"
        jne skipv
        cmp byte [es:di+4], 0x3d
        jne skipv
        lea ax, [di+5]
        mov [tmp], ax
skipv:  xor al, al
        mov cx, 0xffff
        repne scasb
        jmp short nextv
envend: add di, 3               ; the zero, the string count
        mov [selfp], di
        ; copy the path of this file to self
        mov si, di
        mov di, self
        call copyz
        ; dir = TMP/TEMP directory, or the directory part of self
        cmp word [tmp], 0
        je usesel
        mov si, [tmp]
        mov di, dir
        call copyz
        ; make sure the directory ends in a backslash (di is behind the zero)
        lea bx, [di-2]
        cmp bx, dir
        jb havedir
        cmp byte [bx], 0x5c
        je havedir
        cmp byte [bx], 0x2f
        je havedir
        mov byte [bx+1], 0x5c
        mov byte [bx+2], 0
        jmp short havedir
        nop                     ; (keeps a jump displacement from being 0x27)
usesel: mov si, self
        mov di, dir
        call copyd
        ; cut after the last backslash
        mov bx, di
cut:    dec bx
        cmp bx, dir
        jb nodir
        cmp byte [bx], 0x5c
        jne cut
        mov byte [bx+1], 0
        jmp short havedir
nodir:  mov byte [dir], 0
havedir:
        ; temporary file in dir
        mov dx, dir
        xor cx, cx
        mov ah, 0x5a
        int 0x21
        mov byte [step], 2
        jc fail
        mov [hout], ax
        ; open this file
        mov dx, self
        mov ax, 0x3d00
        int 0x21
        mov byte [step], 3
        jc fail
        mov [hin], ax
        mov bx, ax
        mov dx, [payoff]
        mov cx, [payoff+2]
        mov ax, 0x4200
        int 0x21
        mov byte [step], 4
        jc fail
copy:   mov ax, [paysize]
        mov dx, [paysize+2]
        mov cx, ax
        or cx, dx
        jz done
        cmp dx, 0
        jne big
        cmp ax, BUFSZ
        jbe lim
big:    mov ax, BUFSZ
lim:    mov [chunk], ax
        mov cx, ax
        mov bx, [hin]
        mov dx, BUF
        mov ah, 0x3f
        int 0x21
        mov byte [step], 5
        jc fail
        cmp ax, [chunk]
        mov byte [step], 6
        jne fail
        mov cx, ax
        mov bx, [hout]
        mov dx, BUF
        mov ah, 0x40
        int 0x21
        mov byte [step], 7
        jc fail
        cmp ax, [chunk]
        mov byte [step], 8
        jne fail
        mov ax, [chunk]
        sub [paysize], ax
        sbb word [paysize+2], 0
        jmp short copy
done:   mov bx, [hin]
        mov ah, 0x3e
        int 0x21
        mov bx, [hout]
        mov ah, 0x3e
        int 0x21

        ; run it: command tail, FCBs from our PSP
        mov ax, [psp]
        mov word [pb], 0
        mov word [pb+2], 0x80
        mov [pb+4], ax
        mov word [pb+6], 0x5c
        mov [pb+8], ax
        mov word [pb+10], 0x6c
        mov [pb+12], ax
        mov [sss], ss
        mov [ssp], sp
        mov ax, cs
        mov es, ax
        mov bx, pb
        mov dx, dir
        mov ax, 0x4b00
        int 0x21
        mov bx, cs
        cli
        mov ss, [cs:sss]
        mov sp, [cs:ssp]
        sti
        mov ds, bx
        mov es, bx
        mov byte [code], 1
        jc gone
        mov ah, 0x4d
        int 0x21
        mov [code], al
gone:   mov dx, dir
        mov ah, 0x41
        int 0x21
        mov al, [code]
        mov ah, 0x4c
        int 0x21

fail:   mov [errax], ax
        mov bx,self
pp:     mov dl,[bx]
        or dl,dl
        jz pe
        mov ah,2
        int 0x21
        inc bx
        jmp short pp
pe:     mov ax,[payoff]
        call hex
        mov ax,[payoff+2]
        call hex
        mov ax,[errax]
        call hex
        mov ax,[chunk]
        call hex
        mov ax,[hin]
        call hex
        mov ax,[paysize]
        call hex
        mov ax,[errax]
        mov al, [step]
        add al, 0x30
        mov [stepc], al
        mov dx, msg
        mov ah, 9
        int 0x21
        cmp word [dir], 0
        je quit
        mov dx, dir
        mov ah, 0x41
        int 0x21
quit:   mov ax, 0x4c01
        int 0x21

copyd:  lodsb
        mov [di], al
        inc di
        or al, al
        jnz copyd
        ret

; copy the zero terminated string es:si to ds:di (leaves di behind the zero)
copyz:  es lodsb
        mov [di], al
        inc di
        or al, al
        jnz copyz
        ret

msg:    db "APE: cannot run the DOS program in this file (step "
stepc:  db "?", 13, 10, "$"
step:   db 0
psp:    dw 0
tmp:    dw 0
selfp:  dw 0
hin:    dw 0
hout:   dw 0
chunk:  dw 0
sss:    dw 0
ssp:    dw 0
code:   db 0
errax:  dw 0
pb:     times 14 db 0
self:   times 130 db 0
dir:    times 150 db 0

hex:    mov cx, 4
.l:     rol ax, 1
        rol ax, 1
        rol ax, 1
        rol ax, 1
        push ax
        and al, 15
        add al, 0x30
        cmp al, 0x39
        jbe .p
        add al, 7
.p:     mov dl, al
        mov ah, 2
        int 0x21
        pop ax
        loop .l
        mov dl, 0x20
        mov ah, 2
        int 0x21
        ret
