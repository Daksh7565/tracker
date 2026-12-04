# Test videos

Free stock clips from [Pexels](https://www.pexels.com/license/), downloaded 2026-12-04 at 1920×1080. They are for internal testing only: don't publish annotated versions of them, because the Pexels licence doesn't allow showing identifiable people in a bad light.

The `.mp4` files are not committed; this list is.

| File | Source | fps | Camera | Use |
|---|---|---|---|---|
| `pexels-9883925-hd_1920_1080_30fps.mp4` | [Man Sitting Down at Desk with Computer](https://www.pexels.com/video/man-sitting-down-at-desk-with-computer-9883925/) | 30 | still, 56 s | Working; the face-not-visible case |
| `pexels-14084529-hd_1920_1080_25fps.mp4` | [Employees Working in Office](https://www.pexels.com/video/employees-working-in-office-14084529/) | 25 | still, 36 s | Hard scene through glass, several people |
| `pexels-8449543-hd_1920_1080_25fps.mp4` | [Employees Busy Working in the Office](https://www.pexels.com/video/employees-busy-working-in-the-office-8449543/) | 25 | nearly still, 20 s | Phone call vs working |
| `pexels-3253209-hd_1920_1080_25fps.mp4` | [A Woman Using Her Cellphone While Seated In Front Of A Computer](https://www.pexels.com/video/a-woman-using-her-cellphone-while-seated-in-front-of-a-computer-3253209/) | 25 | slow pan, 10 s | Phone detection |
| `pexels-7581202-hd_1920_1080_30fps.mp4` | [People Working on Office using Computer](https://www.pexels.com/video/people-working-on-office-using-computer-7581202/) | 30 | pan, 14 s | Writing on paper; walking |
| `pexels-6773475-hd_1920_1080_30fps.mp4` | [People Working in an Office](https://www.pexels.com/video/people-working-in-an-office-6773475/) | 30 | moving, 10 s | Not useful |
| `pexels-8201293-hd_1920_1080_25fps.mp4` | [People Working in an Office](https://www.pexels.com/video/people-working-in-an-office-8201293/) | 25 | moving, 8 s | Not useful |

Missing: a clip where someone leaves and comes back with their face visible (needed for step 4).

The folder `sample video/` (also not committed) holds two iStock previews and one other clip. The iStock previews are licensed, watermarked files: never commit or share them. The overhead "CAM 1" clip (istockphoto-2226585003) is the closest to real CCTV.

To download them again, run this in PowerShell from the `samples` folder:

```powershell
$files = "8449543-hd_1920_1080_25fps", "14084529-hd_1920_1080_25fps", "7581202-hd_1920_1080_30fps", "8201293-hd_1920_1080_25fps", "6773475-hd_1920_1080_30fps", "3253209-hd_1920_1080_25fps", "9883925-hd_1920_1080_30fps"
foreach ($f in $files) { $id = $f.Split("-")[0]; Invoke-WebRequest "https://videos.pexels.com/video-files/$id/$f.mp4" -OutFile "pexels-$f.mp4" }
```
