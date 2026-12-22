"""The story-script interpreter, ported from ARM9 0x020ac1a0 .. 0x020ad000 (scripts are ppt_data.bin entries; the chapter is entry 6).

Structure (read from the game's code):
* A script request (0x020ace94: entry, offset) copies the commands from `offset` up to and including the first type-1 command (the loader at 0x020ac1a0) - so one entry holds many sub-scripts, each
  started by the scene director of a room (ARM9 0x0209d8bc, per room / chapter flags) with its offset, e.g. 0xb03 (the garden after the clean sweep).
* Command: [type u8][length u8][args], length includes the 2 header bytes.
* The interpreter has 32 slots (0x48 bytes at 0x022106c0). Each frame (0x020acf58): the main loop (0x020ac728) runs commands until one blocks, then the slots' per-frame handlers (0x020ac6b0) run.
  Main loop: take the command at the script pointer, take a free slot, clear it, store the per-frame handler of the type in the slot (table 0x0212df18; 0 = none) and set the slot's "running" flag (1)
  if there is one, call the type's start handler (table 0x0212dd9c) which reads the arguments and returns the next script pointer (0 = the script ends, type 1) and may set the "async" flag (2) of the slot
  (the argument byte read by 0x020aa254). Then: async -> carry on with the next command at once; running and not async -> the script is blocked (state flag 4) until that slot's per-frame handler reports it is
  finished (returns 0), which also frees the script; no per-frame handler -> carry on.
* Start handlers run in the frame the command is reached; so `wait n` started at frame f lets the next command run at frame f + n (checked against a trace of the real game).
This module holds the dispatcher and the handlers whose code was read completely (end 1, wait 5, barrier 9, nothing 11, message 12, sound 17); the actor / camera / animation commands are supplied by the
scene that runs the script (`Env.start(vm, slot, cmd)` / `Env.tick(vm, slot)`), by default they finish at once."""
import struct

MAX_SLOTS = 32
RUNNING, ASYNC = 1, 2                       # slot flags
BLOCKED = 4                                 # state flag


class Command:
    __slots__ = ("pos", "type", "args")

    def __init__(self, pos, type_, args):
        self.pos, self.type, self.args = pos, type_, args

    @property
    def length(self):
        return len(self.args) + 2

    def u8(self, i):
        return self.args[i]

    def u16(self, i):
        return (self.args[i] << 8) | self.args[i + 1]

    def u32(self, i):
        return int.from_bytes(self.args[i:i + 4], "big")


def extract(blob, offset):
    """The sub-script starting at `offset`: its commands up to and including the first type 1 (the loader's copy loop at 0x020ac1cc)."""
    out, pos = [], offset
    while pos + 2 <= len(blob):
        t, n = blob[pos], blob[pos + 1]
        out.append(Command(pos, t, bytes(blob[pos + 2:pos + n])))
        pos += n
        if t == 1 or n < 2:
            break
    return out


class Slot:
    def __init__(self, index):
        self.index = index
        self.clear()

    def clear(self):
        self.flags = 0
        self.type = 0
        self.count = 0                       # +0x10 (wait counter)
        self.forever = False                 # +0x20 of the wait command
        self.actor = 0                       # +0x1b
        self.data = {}


class Env:
    """What the scene supplies: the commands this module does not port. Defaults: they start and finish at once."""
    PER_FRAME = {}                           # type -> True when the game's table 0x0212df18 has a per-frame handler (set by the scene for the types it models)

    def start(self, vm, slot, cmd):
        return None

    def tick(self, vm, slot):
        return False                         # True = still running

    def message(self, vm, slot, entry, offset, pos, flag):
        pass

    def message_active(self):
        return False

    def sound(self, sfx):
        pass


class ScriptVM:
    def __init__(self, commands, env=None):
        self.cmds = commands
        self.by_pos = {c.pos: i for i, c in enumerate(commands)}
        self.env = env or Env()
        self.slots = [Slot(i) for i in range(MAX_SLOTS)]
        self.i = 0                           # script pointer (index into commands)
        self.flags = 0
        self.finished = False
        self.frame = 0
        self.log = []                        # (frame, script position, type, slot) of every command the main loop started

    # -- per-type start handlers (arguments as the game's readers take them) --------------------------------
    def _start(self, slot, cmd):
        t = cmd.type
        if t == 1:                           # end (0x020aa074): slot flag async, returns 0
            slot.flags |= ASYNC
            return 0
        if t == 5:                           # wait (0x020a9d78): u32 frames; 0xffff = until released
            n = cmd.u32(0)
            slot.flags &= ~ASYNC
            slot.count, slot.forever = n, n == 0xFFFF
            return 1
        if t == 9:                           # barrier (0x020a9b30): actor id (0xff = every slot)
            slot.actor = cmd.u8(0)
            return 1
        if t == 11:                          # (0x020a99f0): reads the actor id and the arguments, clears async
            slot.flags &= ~ASYNC
            return 1
        if t == 12:                          # message (0x020a9860): [pad][entry u8][offset u16][position][flag]
            self.env.message(self, slot, cmd.u8(2), cmd.u16(3), cmd.u8(5), cmd.u8(6))
            return 1
        if t == 17:                          # sound (0x020a938c): u16 id
            self.env.sound(cmd.u16(0) & 0xFF)
            return 1
        from rspc.engine import script_cmds
        h = script_cmds.START.get(t)
        if h is not None and hasattr(self.env, "flag_set"):       # commands ported from the lifted handlers (script_cmds.py): flags and actor fields
            self.env.async_next = None
            h(self.env, bytes(cmd.args))
            if self.env.async_next is not None:              # the handler read the async byte (0x020aa254): nonzero lets the script carry on at once
                slot.flags = (slot.flags | ASYNC) if self.env.async_next else (slot.flags & ~ASYNC)
            return 1
        r = self.env.start(self, slot, cmd)
        return 1 if r is None else r

    # per-frame handlers: True = still running
    def _tick(self, slot):
        t = slot.type
        if t == 5:                           # 0x020ab8d4
            if slot.forever:
                slot.count = 0xFFFF
            slot.count -= 1
            if slot.count <= 0:
                slot.count = 0
                return False
            return True
        if t == 9:                           # 0x020ab5cc: until no other slot (with this actor id) is running
            for s in self.slots:
                if s.index == slot.index:
                    continue
                if (slot.actor == 0xFF or s.actor == slot.actor) and s.flags & RUNNING:
                    return True
            return False
        if t == 12:                          # 0x020ab564: while the message system is busy
            return bool(self.env.message_active())
        return bool(self.env.tick(self, slot)) if t in self.env.PER_FRAME else False

    # the types that have a per-frame handler in the game (table 0x0212df18)
    PER_FRAME_TYPES = frozenset({3, 4, 5, 7, 9, 10, 12, 15, 16, 18, 22, 23, 25, 29, 30, 31, 36, 45, 48, 49, 50, 56, 57, 59, 61})

    def _main_loop(self):
        while True:
            if self.flags & BLOCKED:
                return True
            if self.i >= len(self.cmds):
                self.finished = True
                return False
            cmd = self.cmds[self.i]
            slot = next((s for s in self.slots if not s.flags & RUNNING), None)
            if slot is None:
                raise RuntimeError("script slots exhausted")
            slot.clear()
            slot.type = cmd.type
            if cmd.type in self.PER_FRAME_TYPES or cmd.type in self.env.PER_FRAME:
                slot.flags |= RUNNING
            self.log.append((self.frame, cmd.pos, cmd.type, slot.index))
            r = self._start(slot, cmd)
            if cmd.type == 1:
                self.finished = True
                return False
            if r == 0:
                continue
            self.i += 1
            if slot.flags & ASYNC:
                continue
            if slot.flags & RUNNING:
                self.flags |= BLOCKED

    def _update_slots(self):
        for s in self.slots:
            if s.flags & RUNNING and not self._tick(s):
                s.flags &= ~RUNNING
                if not s.flags & ASYNC:
                    self.flags &= ~BLOCKED

    def step(self):
        """One frame (0x020acf58): the main loop, then the slots' per-frame handlers. Returns False once the script has ended."""
        if not self.finished:
            if self._main_loop():
                self._update_slots()
        self.frame += 1
        return not self.finished
