Rocket Slime - native port (Windows and Linux)

This program contains no part of the game. You need your own ROM of
"Dragon Quest Heroes: Rocket Slime" (USA), unpacked as a .nds file.

Start
  Windows:  double-click RocketSlimePort.exe and choose your ROM.
            If Windows warns about an unknown program: "More info", "Run anyway".
  Linux:    ./rocketslime          (or: ./rocketslime path/to/rom.nds)
  You can also drop the .nds file on the window. The program remembers it.

Keys
  Arrows      move                 Z  A      X  B      S  X      A  Y
  Q / W       L / R                Enter  START       Right Shift  SELECT
  Mouse on the lower screen: stylus. A game controller works as well.
  F5 / F9     quick save / load    Tab (hold)  fast forward
  F2          screens above each other / side by side
  F3          sharp / smooth       F4  sound      F11  full screen
  F10         another ROM          F1  this list  Esc  quit

Your save
  The game's own save is written by itself, to rocketslime.sav:
  Windows:  %APPDATA%\RocketSlimePort\
  Linux:    ~/.local/share/RocketSlimePort/
  It is a plain 8 KB save, as other DS emulators use them.

SDL2 (zlib licence, libsdl.org) shows the window and plays the sound.
Not affiliated with Square Enix or Nintendo.
