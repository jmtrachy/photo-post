# Spike: does the Z8 record the AF point in a readable form?

Issue [#9](https://github.com/jmtrachy/photo-post/issues/9).

**Yes.** `exiftool` reads the position and size of the focus area from both the NEF and the JPG, in pixels of the full-size photo.

**But it shows where the camera was aiming, not what came out sharp.** It's a clue for picking the primary subject, and must never reject a photo on its own.

## What was checked
- Ten photos, each as NEF and JPG, read from copies. They're two bursts 0.64 s apart: `DSC_1210`–`DSC_1216` and `DSC_1217`–`DSC_1219`.
- Nikon Z8 firmware 02.10, NIKKOR Z 70-200mm f/2.8 VR S II, `exiftool` 13.68, 8256×5504 horizontal photos.
- Command: `exiftool -a -G1 -s <file>`

## Fields
All are in the Nikon maker notes. In every pair, the NEF and the JPG had the same AF values.

| Field | Value in the samples | Meaning |
|---|---|---|
| `AFCoordinatesAvailable` | Yes | Whether the position below is filled in |
| `AFImageWidth`, `AFImageHeight` | 8256, 5504 | The size of the frame the position refers to |
| `AFAreaXPosition`, `AFAreaYPosition` | 4128, 2752 | Center of the focus area |
| `AFAreaWidth`, `AFAreaHeight` | 291, 323 | Size of the focus area |
| `AFAreaMode` | Dynamic Area (S) | Focus area mode |
| `SubjectDetection` | People | Subject detection setting |
| `FocusDistance` | 13.0 m, 19.5 m, 39.0 m | Distance focused on, in coarse steps |
| `FocusResult` | Focus | The camera's own verdict. **Not useful:** it says "Focus" on the missed frames too |

`AFAreaMode` appears twice, as "Dynamic" and as "Dynamic Area (S)". `AFPointsUsed` and `AFPoint` aren't recorded.

`exif.py` runs exiftool with `-fast2`, which skips the maker notes, so these fields don't come back. `-fast` returns them.

`exif.py` also uses `-n`, which returns numbers instead of the text in the table: `AFCoordinatesAvailable` is 1, `AFAreaMode` 204, `SubjectDetection` 2, `FocusResult` 1, and `FocusDistance` has no unit (39.01…).

Reading the maker notes is cheap. For the 20 sample files, `-fast` took 0.20 s and `-fast2` 0.14 s.

The maker notes also number the bursts, which may help [#16](https://github.com/jmtrachy/photo-post/issues/16) (burst grouping): `BurstStartImageNumber` is the file number of the burst's first photo, and `BurstShotNumber` is the position within it.

## Mapping to the photo
The origin is the top left corner. As fractions of the frame:

```
left   = (AFAreaXPosition - AFAreaWidth  / 2) / AFImageWidth
top    = (AFAreaYPosition - AFAreaHeight / 2) / AFImageHeight
width  = AFAreaWidth  / AFImageWidth
height = AFAreaHeight / AFImageHeight
```

Use it only when `AFCoordinatesAvailable` is Yes (`1` with `-n`). Fractions work on a preview of any size.

## What the bursts show
The area was in the exact center of all ten photos. Four were looked at with the area drawn on them:

| Photo | Under the area | `FocusDistance` | What's sharp |
|---|---|---|---|
| 1213 | The intended player | 13.0 m | The intended player |
| 1217 | A teammate farther back | 13.0 m | **The intended player:** not a miss |
| 1218 | The background | 19.5 m | The intended player is going soft |
| 1219 | An opponent farther back | 39.0 m | The opponent. The intended player is blurred |

- **1217 is why the area can't be trusted alone.** It had slipped off the player, but the focus was still right. The photo is weaker for another reason, the player close behind the subject, which is [#70](https://github.com/jmtrachy/photo-post/issues/70).
- **A jump in `FocusDistance` lined up with the misses.** It was 13.0 m for the whole first burst and for 1217, then changed for 1218 and 1219. That's promising but thin evidence: two misses in one burst, with a single frame before the jump.
- **Sharpness inside the area doesn't find misses.** 1219 scored highest of the ten (variance of the Laplacian: 74, the others 41–66), because the wrong player really is in focus there.
- **Grass misleads whole-frame sharpness.** In 1210–1218, nearly all of the sharpest parts of the frame were turf.

## Not verified
- **Areas away from the center.** The photographer always keeps the area in the center, so the samples can't confirm the mapping anywhere else, or that the position is the area's center rather than some other reference point. Check both on real files before relying on them.
- **Adjustments while tracking.** The camera may follow a player within the dynamic area, but the recorded position never moved in either burst. If it did adjust, these fields don't show it.
- **Vertical photos and DX crop.** Neither was in the samples. Vertical photos may need the position rotated along with the photo.
- **Other focus area modes**, such as 3D-tracking and the wide and auto areas.

## How later issues should use it
Because the area is always in the center, its position adds little to the "distance from center" clue that #17 already has. Don't count the two as independent evidence.

- **[#17](https://github.com/jmtrachy/photo-post/issues/17) Primary subject:** treat a person under the area as a weak clue, and let the player followed through the burst outweigh it. In 1217–1219 the area was on the wrong person or on nobody. That burst has only three frames, so following the player across bursts a moment apart would help too.
- **[#18](https://github.com/jmtrachy/photo-post/issues/18) Subject sharpness:** measure the subject's crop, not the focus area, and keep the turf out of it.
- **[#19](https://github.com/jmtrachy/photo-post/issues/19) Focus elsewhere:** decide by comparing the subject's sharpness with other people and the background. A `FocusDistance` jump within the burst can raise the confidence. Neither the area, the distance nor `FocusResult` may reject a photo alone. A jump can also be correct, when the photographer switches players.
- **Storing it:** the first of these issues to need the fields should switch `exif.py` to `-fast` and add the columns in a new migration. Photos that already have camera data must be read again, because that step skips them.
