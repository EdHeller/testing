"""In-game sound: BGM (looping sequences rendered by rspc.rom.sseq from the ROM's SDAT, in a background thread) and sound effects (SE sequence ids 100..170 of the same archive).
Nothing is rendered ahead of time or saved; every sound is synthesised from the user's ROM at first use and kept in memory. Without an audio device everything is silently skipped."""
import os
import threading

# scene name (Game._make) -> BGM sequence id, measured at the game's BGM setter 0x0201bbd8 (None keeps the current song)
SCENE_BGM = {"opening": 45, "intro": 45, "handoff": 45, "title": 43, "fileselect": 43, "garden_lose": 38, "intro_challenge": 38, "leaf_challenge": 38, "tutorial": 38, "garden": 38, "garden_after": 38,
             "garden_free": 38, "result": 38, "boingburg": 42, "garden_town": 42, "town_attack": 42, "town_tank": 42, "town_attack2": 42, "town_script2": 42, "day2_house": 42,
             "day2_town": 42, "day2_balls": 42, "day2_town2": 42, "day3_house": 42, "day3_town": 42, "world_map": 44, "chapter_card": 44, "day2_trip": 44}
SCENE_BGM.update({k: 40 for k in ("forest_intro", "forest_play", "forest_box", "forest_box2", "forest_play2", "forest_carry", "forest_results", "forest_mother", "forest_room2", "forest_wise",
                                  "forest_stony", "forest_room2c", "forest_cart", "forest_trip2", "forest_trip2_room2", "forest_trip2_room3", "forest_room2d", "forest_room3", "forest_look",
                                  "forest_room3b", "forest_gate", "forest_room3c", "forest_room2b")})


def bgm_for(scene, current):
    """The song a scene asks for; scenes without an entry keep whatever is playing."""
    return SCENE_BGM.get(scene, current)
# sound-effect ids of the game's PlaySE (0x0202fdc0) calls by event
SE = {"confirm": 100, "cancel": 101}


CURRENT = None


def play_se(sid):
    """Play sound effect `sid` on the running game's audio (no-op without one)."""
    if CURRENT is not None:
        CURRENT.se(sid)


class Audio:
    def __init__(self, rom):
        global CURRENT
        CURRENT = self
        self.ok = False
        self.rom = rom
        self.cur = None
        self._cache = {}
        self._lock = threading.Lock()
        self._gen = 0
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=32768, size=-16, channels=2, buffer=1024)
            pygame.mixer.set_num_channels(10)
            from rspc.rom.sdat import Sdat
            self.sdat = Sdat(rom.read("sound_data.sdat"))
            self.ok = True
        except Exception:
            self.ok = False

    def _render(self, sid):
        from rspc.rom.sseq import song
        with self._lock:
            if sid not in self._cache:
                self._cache[sid] = song(self.sdat, sid)
            return self._cache[sid]

    def bgm(self, sid):
        """Start song `sid` (looping, with its intro) unless it is already playing; None stops the music."""
        if not self.ok or sid == self.cur:
            return
        self.cur = sid
        self._gen += 1
        import pygame
        pygame.mixer.Channel(0).stop()
        if sid is None:
            return
        gen = self._gen

        def work():
            intro, body = self._render(sid)
            if gen != self._gen:
                return
            mk = lambda a: pygame.sndarray.make_sound(a.copy())
            ch = pygame.mixer.Channel(0)
            if body is None or not len(body):
                ch.play(mk(intro)); return
            if len(intro):
                ch.play(mk(intro)); ch.queue(mk(body))
                self._loop = (gen, mk(body))
            else:
                ch.play(mk(body), loops=-1)
                return
            self._loop = (gen, mk(body))
        threading.Thread(target=work, daemon=True).start()

    def tick(self):
        """Call once a frame: after the intro has played, the body loops forever."""
        if not self.ok:
            return
        lp = getattr(self, "_loop", None)
        if lp and lp[0] == self._gen:
            import pygame
            ch = pygame.mixer.Channel(0)
            if ch.get_queue() is None and ch.get_busy():
                ch.queue(lp[1])

    def se(self, sid):
        if not self.ok:
            return
        import pygame

        def work():
            intro, body = self._render(sid)
            snd = pygame.sndarray.make_sound(intro.copy())
            snd.play()
        threading.Thread(target=work, daemon=True).start()
