# Side by side: real game vs port, frame for frame

| port scene | frames | pictures | median distance | worst | median lag (frames) | first > 40 |
|---|---|---|---|---|---|---|
| intro | 120..240 | 2 | 73.9 | 146.5 | 300 | 120 |
| boingburg | 360..1320 | 9 | 23.1 | 90.6 | 360 | 480 |
| garden | 1440..3840 | 21 | 10.4 | 71.9 | 360 | 1680 |
| tutorial | 3960..4200 | 3 | 95.6 | 159.0 | 720 | 4080 |
| leaf_challenge | 4320..5280 | 9 | 14.5 | 17.1 | 0 | - |
| result | 5400..5880 | 5 | 20.1 | 20.7 | -840 | - |
| garden_after | 6000..10440 | 38 | 96.5 | 148.6 | - | 6000 |
| garden_free | 10560..10680 | 2 | 97.4 | 100.7 | - | 10560 |
| garden_town | 10800..12600 | 16 | 102.7 | 104.7 | - | 10800 |
| town_attack | 12720..15000 | 20 | 95.3 | 100.6 | - | 12720 |
| town_tank | 15120..15840 | 7 | 101.2 | 105.5 | - | 15120 |
| town_attack2 | 15960..16920 | 9 | 96.7 | 153.9 | - | 15960 |
| town_script2 | 17040..18960 | 17 | 97.1 | 99.4 | - | 17040 |
| chapter_card | 19080..19560 | 5 | 152.4 | 153.5 | - | 19080 |
| world_map | 19680..19920 | 3 | 44.7 | 148.9 | - | 19680 |
| forest_intro | 20040..20760 | 7 | 64.8 | 66.4 | - | 20040 |
| forest_play | 20880..20880 | 1 | 62.5 | 62.5 | - | 20880 |
| forest_box | 21000..21840 | 8 | 63.0 | 64.4 | - | 21000 |
| forest_box2 | 21960..23040 | 10 | 65.2 | 65.7 | - | 21960 |
| forest_carry | 23160..26880 | 32 | 62.9 | 67.1 | - | 23160 |
| forest_room2 | 27000..27120 | 2 | 59.7 | 60.1 | - | 27000 |
| forest_wise | 27240..30000 | 24 | 60.8 | 66.4 | - | 27240 |
| forest_room2b | 30120..30360 | 3 | 59.2 | 60.1 | - | 30120 |
| forest_stony | 30480..31560 | 10 | 63.5 | 64.9 | - | 30480 |
| forest_room2c | 31680..31680 | 1 | 60.8 | 60.8 | - | 31680 |
| forest_cart | 31800..32400 | 6 | 59.7 | 64.7 | - | 31800 |
| forest_room2d | 32520..32520 | 1 | 61.0 | 61.0 | - | 32520 |
| forest_room3 | 32640..32640 | 1 | 62.3 | 62.3 | - | 32640 |
| forest_look | 32760..34200 | 13 | 64.8 | 69.4 | - | 32760 |
| forest_room3b | 34320..34800 | 5 | 63.2 | 67.5 | - | 34320 |
| forest_gate | 34920..37560 | 23 | 59.6 | 65.2 | - | 34920 |
| forest_room3c | 37680..39960 | 20 | 60.4 | 68.5 | - | 37680 |
| forest_mother | 40080..41760 | 15 | 94.8 | 122.7 | - | 40080 |
| forest_results | 41880..43200 | 12 | 150.3 | 153.9 | - | 41880 |
| day2_house | 43320..43440 | 2 | 58.2 | 58.7 | - | 43320 |
| day2_balls | 43560..49560 | 51 | 54.0 | 57.3 | - | 43560 |
| day2_town2 | 49680..49800 | 2 | 51.7 | 51.9 | - | 49680 |
| day2_trip | 49920..50880 | 9 | 56.6 | 153.9 | - | 49920 |
| forest_trip2 | 51000..51600 | 6 | 56.7 | 58.1 | - | 51000 |
| forest_trip2_room2 | 51720..52080 | 4 | 60.2 | 60.7 | - | 51720 |
| forest_trip2_room3 | 52200..53640 | 13 | 67.0 | 68.6 | - | 52200 |
| forest_room4_entry | 53760..54480 | 7 | 59.7 | 68.3 | - | 53760 |
| forest_room4 | 54600..55440 | 8 | 51.6 | 54.5 | - | 54600 |
| forest_room4_rescue | 55560..56040 | 5 | 58.9 | 60.0 | - | 55560 |
| forest_room4_after | 56160..56160 | 1 | 52.3 | 52.3 | - | 56160 |
| forest_back3 | 56280..57360 | 10 | 65.9 | 68.6 | - | 56280 |
| forest_back2 | 57480..57960 | 5 | 59.5 | 62.2 | - | 57480 |
| forest_back1 | 58080..58680 | 6 | 56.5 | 58.0 | - | 58080 |
| forest_return | 58800..59640 | 8 | 65.8 | 154.2 | - | 58800 |
| day3_town | 59760..60240 | 5 | 51.2 | 52.6 | - | 59760 |

## What this first open-loop replay shows (numbers only; pictures stay outside the project)
* The port's bot plays days 1-3 in 60,248 frames (about 17 minutes of game time). Its key stream (BOT_RECORD) was replayed on the real game from boot (tools/side_by_side.py, 720 idle frames of lead because the real boot and logos take longer than the port's opening; a one-frame press held for 3 frames).
* Frames 0..~4300 line up (distance 0.5-12 on most pictures: the garden, Bo's talk, the tutorial); the real narration text runs about 480 frames behind the port's (the port's story scene is shorter than the real one: boingburg frames 480..720 have the real game still typing the opening story when the port is already in town).
* From the leaf challenge on the real game is late: the countdown starts later than in the port, the same keys then play a different run, the 61 leaves are not cleared in the same time, and everything afterwards (distance ~60-100) shows the real game in another place. An open-loop replay cannot continue past the first timing difference; it needs the real driver's closed loop (wait for the real game to be ready, then give the port policy's keys) per phase: tools/real_bot.py phases.
* Walking and blasts themselves were compared separately and exactly: tools/walk_lockstep.py (garden, random key holds: 0.000 px drift) and tools/blast_lockstep.py (leaf arena, random blasts: free flight and left/right walls exact; vertical walls and some diagonal wall cases still 1-4 px off).
