# port vs real (nearest picture, grey 4x4; distance = rms of the grey difference)

| scene | pictures | median dist | worst dist | where it differs most (screen x,y of 32x32 blocks) | still in port, animated in real |
|---|---|---|---|---|---|
| opening | 1 | 10.8 | 10.8 | lower 0,128, lower 0,160, lower 192,128 | - |
| nameentry | 4 | 39.8 | 50.9 | lower 0,160, lower 224,0, lower 224,160 | - |
| intro | 52 | 2.1 | 6.4 | lower 32,64, lower 64,64, lower 96,64 | - |
| boingburg | 165 | 11.1 | 27.6 | lower 32,160, lower 0,160, lower 192,128 | - |
| garden | 426 | 7.1 | 12.8 | lower 32,0, lower 96,0, lower 160,0 | - |
| tutorial | 63 | 16.5 | 33.3 | lower 192,160, lower 32,64, lower 192,128 | lower 0,64; lower 32,64; lower 64,64; lower 160,64; lower 192,64; lower 224,64 |
| leaf_challenge | 312 | 13.9 | 21.7 | lower 96,96, lower 64,64, lower 32,64 | - |
| result | 112 | 12.2 | 24.3 | lower 128,64, lower 96,64, lower 128,0 | - |
| garden_after | 758 | 25.5 | 29.5 | lower 64,96, lower 128,96, lower 128,64 | - |
| garden_free | 22 | 39.3 | 42.5 | lower 192,0, lower 32,0, lower 0,64 | - |
| garden_town | 322 | 39.9 | 42.9 | lower 128,128, lower 128,0, lower 64,160 | lower 0,64; lower 0,96 |
| town_attack | 394 | 39.4 | 44.7 | lower 192,0, lower 0,0, lower 32,0 | - |
| town_tank | 149 | 37.3 | 43.7 | lower 160,160, lower 128,160, lower 192,64 | - |
| town_attack2 | 173 | 38.9 | 42.9 | lower 192,160, lower 0,0, lower 0,160 | - |
| town_script2 | 317 | 36.2 | 38.6 | lower 160,64, lower 0,0, lower 64,64 | - |
