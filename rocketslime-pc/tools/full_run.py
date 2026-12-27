"""The whole game in one line, from power-on to the staff roll, by real button presses only.

full_run.py play OUT [SEED]     plays all phases of real_bot.py in story order, then fetches the slimes still missing, then the celebration. Every phase starts where the one before it ended. A lost phase is
                                played again from its start a little later, after several losses the one before it, too. Stopped or crashed: the same command goes on where it was.
full_run.py replay MOVIE [N]    the proof: switches the game on and only presses the recorded buttons, no save state, no reload, no bot; stops after N frames or at the end.

While playing, the buttons of every frame are recorded along the line that counts (a reload throws away the frames behind it). OUT/line.mov = the recording: 2 bytes a frame, buttons only, nothing of the game."""
import array, faulthandler, hashlib, json, os, signal, sys, time, traceback, zlib
os.environ.setdefault("RSPC_BLIND", "1")
import ctypes
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [os.path.join(_root, "recomp", "shim"), os.path.join(_root, "tools"), _root]      # the port in place of the emulator
import real_bot as R

# slime phases: which slimes they bring home (numbers of the game's own list); a number alone = how many, where they are not known one by one
CAPS = dict(cap_bluff=2, cap_tomb={25, 39, 23}, cap_tomb2=4, cap_mount=3, cap_mount2=3, cap_forest={54, 19, 21, 26}, cap_forest2={43, 44}, cap_mount3={71, 29}, cap_mount4={50}, cap_well={80, 45},
            cap_wood={49, 58}, cap_mount5={87}, cap_tomb3={48})
LATE = dict(prize_first={35}, prize_wall={34, 67}, prize_yard={53}, prize_tank={89}, prize_tomb={51, 40}, prize_pen={84, 88}, prize_wires={59}, prize_pinball={65}, prize_bluff={73, 46, 75, 47}, prize_cave={86, 90, 91},
            prize_forest={55, 57}, prize_statue={56}, prize_leaves={18, 20}, prize_crystal={28}, prize_garden={64, 93}, prize_tanks6={36, 76}, well_slimes={60, 69}, coaster={94})
LONG = dict(flucifer=1500000, slival2=1500000, top_ring=1200000, slival3=1200000, slival4=1200000, prize_tanks6=900000)       # frames after which a phase counts as hung
SKIP = {"top_ring_raid", "well_slimes", "celebration"} | set(CAPS) | {p for p in LATE if p.startswith("prize_")}
ENDS = dict(trip3={70})       # rooms a phase has to end in, where its own answer is not enough: some take a faint and the bed for a success
FN = dict(R.PHASES)
STORY = [n for n, _ in R.PHASES if n not in SKIP]


class Hung(Exception):
    pass


class Movie:
    """The buttons pressed since power-on. Chunks form a tree: a save closes the chunk, a load goes on from the chunk the state belongs to."""

    def __init__(self, emu):
        self.emu, self.at, self.cur, self.known, self.loads, self.played, self.limit, self.seen = emu, None, array.array("H"), {}, 0, 0, None, time.time()
        cyc, sv, st = emu.cycle, emu.savestate.save_file, emu.savestate.load_file

        def cycle(*a):
            self.cur.append(emu.keys & 0xFFFF); cyc(); self.played += 1; self.seen = time.time()
            if self.limit and self.played > self.limit:
                self.limit = None
                raise Hung("too many frames")

        def save(fn):
            if self.cur:
                self.at, self.cur = (self.at, self.cur), array.array("H")
            sv(fn); self.known[os.path.abspath(fn)] = self.at

        def load(fn):
            self.at, self.cur = self.known[os.path.abspath(fn)], array.array("H")          # an unknown state is an error: it is not part of this line
            st(fn); self.loads += 1
        emu.cycle, emu.savestate.save_file, emu.savestate.load_file = cycle, save, load

    def line(self):
        parts, n = [self.cur], self.at
        while n:
            parts.append(n[1]); n = n[0]
        out = array.array("H")
        for p in reversed(parts):
            out.extend(p)
        return out


def machine(g):
    return hashlib.sha1(ctypes.string_at(g.l.nds_ptr(3), g.l.nds_get(4))).hexdigest()


def play(out, seed):
    faulthandler.register(signal.SIGUSR1)
    run = R.Run(out); r = run.real; g = r.emu.g; m = Movie(r.emu); t0 = time.time()
    log = os.path.join(out, "progress.json"); P = dict(done=[], repeats={}, back={}, loads=0, played=0, gain={}, sweep=0, n=0, marks=[])
    f = lambda k: os.path.join(out, "at_%03d" % k)

    def keep():
        """the end of a phase: state, buttons and list on disk"""
        k = len(P["done"]); r.save(f(k) + ".dst"); line = m.line()
        assert len(line) == g.l.nds_get(7), (len(line), g.l.nds_get(7))
        P["marks"] = P["marks"][:k] + [[len(line), machine(g)]]
        open(f(k) + ".mov", "wb").write(zlib.compress(line.tobytes(), 9)); P["loads"], P["played"], P["n"] = m.loads, m.played, run.n
        json.dump(P, open(log + ".new", "w")); os.replace(log + ".new", log)

    def back(k):
        """to the end of phase number k"""
        P["done"] = P["done"][:k]
        fn = os.path.abspath(f(k) + ".dst")
        if fn not in m.known:
            a = array.array("H"); a.frombytes(zlib.decompress(open(f(k) + ".mov", "rb").read())); m.known[fn] = (None, a)
        r.load(fn); run.layer, run.layer_sig = None, None
        for k in list(P["gain"]):
            if k not in P["done"]:
                del P["gain"][k]

    if os.path.exists(log):
        P = json.load(open(log)); m.loads, m.played, run.n = P["loads"], P["played"], P["n"]; back(len(P["done"]))
    else:
        P["seed"] = seed; keep()

    def alarm(*_):
        if time.time() - m.seen > 240:                            # the bot thinks for ever without a frame
            m.seen = time.time(); raise Hung("no frame for 240 s")
        signal.alarm(60)
    signal.signal(signal.SIGALRM, alarm); signal.alarm(60)

    def once(name, wait):
        """One try. True = ok."""
        for _ in range(wait):
            r.frame(())
        m.limit = m.played + LONG.get(name, 600000)
        try:
            ok = bool(FN[name](run))
            if ok and R._room_id(r) not in ENDS.get(name, {R._room_id(r)}):
                run.say("full run:", name, "ends in the wrong room", R._room_id(r)); ok = False
            return ok
        except Hung as e:
            run.say("full run:", name, "HUNG", e); signal.alarm(60)
        except Exception:
            run.say("full run:", name, "ERROR", traceback.format_exc().strip().replace("\n", " | ")[-600:])
        finally:
            m.limit = None
        return False

    def said(name, what):
        P["done"].append(name); keep()
        run.say("FULL RUN phase", len(P["done"]), name, what, "| line", P["marks"][-1][0], "played", m.played, "reloads", m.loads, "slimes", len(R._saved(run)), "gold", r.gold(), "room", R._room_id(r),
                "| %.0f min" % ((time.time() - t0) / 60))

    def story(name):
        for total in range(40):
            for t in range(4):
                k = P["repeats"].get(name, 0); P["repeats"][name] = k + 1
                if once(name, 37 * k % 601 + (P.get("seed", 0) if name in ("garden_free", "day4", "day5", "tomb3", "day7", "mountain") else 0)):          # the seed: another line of play (the opening itself always ends at the same frame)
                    said(name, "ok, try %d" % (k + 1)); return True
                run.say("FULL RUN lost", name, "try", k + 1, "room", R._room_id(r), "hearts", R._actor_pos(r, 0)[3], "| %.0f min" % ((time.time() - t0) / 60)); run.checkpoint(name + "_lost"); back(len(P["done"]))
            b = min(1 + total, 4, len(P["done"])); run.say("FULL RUN back by", b, "phases"); back(len(P["done"]) - b); return None
        return False

    def lacks(name, want):
        return want - set(R._saved(run)) if isinstance(want, set) else set() if P["gain"].get(name, 0) >= want else {name}

    def sweep(table, enough):
        """the trips for slimes, again and again until enough are home"""
        for lap in range(8):
            for name, want in table.items():
                if len(R._saved(run)) >= enough and enough < 100 and lap:
                    return True
                missing = set(range(100)) - set(R._saved(run))
                if not lacks(name, want) or enough == 100 and not isinstance(want, set) and not missing - set().union(*(w for w in table.values() if isinstance(w, set))):
                    continue
                old = len(R._saved(run)); here = len(P["done"])
                for t in range(3):
                    k = P["repeats"].get(name, 0); P["repeats"][name] = k + 1
                    if name != "cap_bluff" or lap or R._room_id(r) == 6:
                        m.limit = m.played + 60000
                        try:
                            for _ in range(37 * t): r.frame(())
                            R._get_home(run)
                        except Hung: run.say("full run: way home HUNG")
                    once(name, 37 * k % 601)
                    if len(R._saved(run)) > old:
                        break
                    run.say("FULL RUN no slime from", name, "try", k + 1, "room", R._room_id(r)); back(here)
                P["gain"][name] = P["gain"].get(name, 0) + len(R._saved(run)) - old
                if len(R._saved(run)) > old:
                    said(name, "+%d" % (len(R._saved(run)) - old))
            run.say("FULL RUN lap", lap + 1, "slimes", len(R._saved(run)), "missing", sorted(set(range(100)) - set(R._saved(run))) if enough == 100 else "")
            if len(R._saved(run)) >= enough:
                return True
        return False

    def home(tries=8):
        for t in range(tries):
            if t: back(len(P["done"]))
            if way_home(37 * t): return True
        return False

    def way_home(wait):
        m.limit = m.played + 60000; calm = 0
        try:
            for _ in range(wait): r.frame(())
            for _ in range(20000):                                # the story may still be talking (after the last battle: results, the way home)
                s = R._actor_pos(r, 0)[2]; calm = calm + 1 if s == 0 else 0
                if calm > 200:
                    break
                r.frame({R.pygame.K_z} if s != 0 and r.f % 24 < 3 else set())
            return R._get_home(run)
        except Hung: return False
        finally: m.limit = None

    while True:
        todo = [n for n in STORY if n not in P["done"]]
        name = todo[0] if todo else None
        if name == "goonins" and len(R._saved(run)) < 50:
            if not sweep(CAPS, 50): run.say("FULL RUN: fifty slimes not reached"); return False
        if name == "goonins": home()
        if name is None:
            break
        story(name)
    if not home() or not sweep(dict(LATE, **CAPS), 100):
        run.say("FULL RUN: not all slimes home:", sorted(set(range(100)) - set(R._saved(run)))); return False
    for n in range(8):
        if n: back(len(P["done"]))
        if home() and once("celebration", 37 * n): break
    else: run.say("FULL RUN: no celebration"); return False
    said("celebration", "ok")
    for _ in range(4000):                                     # that's all, slimes
        r.frame(())
    said("end", "ok"); g_line = m.line(); open(os.path.join(out, "line.mov"), "wb").write(zlib.compress(g_line.tobytes(), 9)); run.say("FULL RUN COMPLETE: line", len(g_line), "frames, played", m.played, "reloads", m.loads)
    return True


def replay(fn, n=None):
    """Power on and press. Marks (frame, sha1 of the whole machine) from progress.json beside the movie are compared on the way."""
    a = array.array("H"); a.frombytes(zlib.decompress(open(fn, "rb").read())); log = os.path.join(os.path.dirname(fn), "progress.json")
    P = json.load(open(log)) if os.path.exists(log) else dict(marks=[], done=[]); marks = {k: (i, h) for i, (k, h) in enumerate(P["marks"])}
    r = R.Real(os.environ["RSPC_ROM"]); g = r.emu.g; f, bad, t0 = g.l.nds_frame, 0, time.time(); names = ["power-on"] + P["done"]
    for i in range(min(len(a), n or len(a)) + 1):
        if i in marks:
            k, h = marks[i]; ok = machine(g) == h; bad += not ok
            print("REPLAY %9d %-18s %s  %.0f s" % (i, names[k] if k < len(names) else "?", "same" if ok else "DIFFERENT", time.time() - t0), flush=True)
            if bad > 2: break
        if i < len(a): f(a[i], 0, 0, 0)
    r.emu.keys = 0; g.keys = 0; r.shot(os.path.splitext(fn)[0] + "_replay.png")
    print("REPLAY DONE", i, "frames,", bad, "differences, slimes", r.emu.memory.unsigned.read_byte(0x022143A9), "%.0f s" % (time.time() - t0), flush=True); return not bad


if __name__ == "__main__":
    if sys.argv[1] == "play": ok = play(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 0)
    else: ok = replay(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else None)
    sys.exit(0 if ok else 1)
