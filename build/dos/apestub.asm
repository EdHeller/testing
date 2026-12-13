; The real-mode DOS stub of an APE file whose header DOS reads as an MZ program (see docs/DOS_IN_APE.md).
; It runs the DOS program (a DJGPP .exe with CWSDSTUB.EXE in front) that is carried inside the same file: it copies it to a temporary file,
; runs it with the command line it was given, deletes the file and exits with the program's exit code. 386 code (the DOS program needs a 386 anyway), no byte 0x27 (the shell string
; must not be closed by it). Build: nasm -f bin apestub.asm -o apestub.bin  (the builder checks for 0x27).
; The temporary file goes to the directory that TMP or TEMP names, else the directory of the file itself.
        bits 16
        org 0
        dw 0                    ; the zero relocations of the header patch this word
start:  jmp short main          ; the header's e_ip is 2
payoff: dd 0                    ; file offset of the DOS program   (from the trailer, or filled in by the linker)
paysize: dd 0                   ; its size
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
        ; temporary file dir + "APxxxx.EXE" (xxxx: from the clock); AH=3Ch creates it
        mov di, dir
fz:     cmp byte [di], 0
        je fze
        inc di
        jmp short fz
fze:    mov [dend], di
        mov ah, 0x2c
        int 0x21
        mov [stamp], dx
        mov di, [dend]
        mov word [di], 0x5041           ; "AP"
        mov ax, [stamp]
        mov cx, 4
        add di, 2
hexl:   rol ax, 1
        rol ax, 1
        rol ax, 1
        rol ax, 1
        mov bx, ax
        and bl, 15
        add bl, 0x41                    ; letters A-P
        mov [di], bl
        inc di
        loop hexl
        mov word [di], 0x452e           ; ".E"
        mov word [di+2], 0x4558         ; "XE"
        mov byte [di+4], 0
        mov dx, dir
        xor cx, cx
        mov ah, 0x3c
        int 0x21
        jc fail
        mov [hout], ax
        ; open this file
        mov dx, self
        mov ax, 0x3d00
        int 0x21
        jc fail
        mov [hin], ax
        mov bx, ax
        ; where the program is, when the linker has filled in payoff and paysize (offsets 4 and 8 of this module): then there is no trailer to find and
        ; other data (a zip archive for example) may follow the program
        mov ax, [payoff]
        or ax, [payoff+2]
        jnz seekpay
        ; the trailer: 48 bytes "CDOSNAT1", offset (8 bytes), size (8 bytes), 16 unused, "CDOSNAT1". It is the last thing in the file, or sits right
        ; before the offset in the macOS trailer "CSDLNAT1" (its first number is where the original file ends).
        mov cx, -1
        mov dx, -48
        mov ax, 0x4202
        int 0x21
        jc fail
        call rd48
        cmp word [BUF], 0x5343          ; "CS" of CSDLNAT1
        jne gotit
        mov dx, [BUF+8]                 ; where the original file ends (low 32 bits)
        mov cx, [BUF+10]
        sub dx, 48
        sbb cx, 0
        mov bx, [hin]
        mov ax, 0x4200
        int 0x21
        jc fail
        call rd48
gotit:  cmp word [BUF], 0x4443          ; "CD"
        jne fail
        mov ax, [BUF+8]
        mov [payoff], ax
        mov ax, [BUF+10]
        mov [payoff+2], ax
        mov ax, [BUF+16]
        mov [paysize], ax
        mov ax, [BUF+18]
        mov [paysize+2], ax
seekpay:
        mov bx, [hin]
        mov dx, [payoff]
        mov cx, [payoff+2]
        mov ax, 0x4200
        int 0x21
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
        jc fail
        cmp ax, [chunk]
        jne fail
        mov cx, ax
        mov bx, [hout]
        mov dx, BUF
        mov ah, 0x40
        int 0x21
        jc fail
        cmp ax, [chunk]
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

fail:   mov dx, msg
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

rd48:   mov bx, [hin]
        mov cx, 48
        mov dx, BUF
        mov ah, 0x3f
        int 0x21
        jc fail
        cmp ax, 48
        jne fail
        ret

; copy the zero terminated string es:si to ds:di (leaves di behind the zero)
copyz:  es lodsb
        mov [di], al
        inc di
        or al, al
        jnz copyz
        ret

msg:    db "APE: cannot run the DOS program in this file.", 13, 10, "$"
psp:    dw 0
tmp:    dw 0
selfp:  dw 0
hin:    dw 0
dend:   dw 0
stamp:  dw 0
hout:   dw 0
chunk:  dw 0
sss:    dw 0
ssp:    dw 0
code:   db 0
pb:     times 14 db 0
self:   times 130 db 0
dir:    times 150 db 0
