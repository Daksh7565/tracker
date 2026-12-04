# Test videos

Free stock clips from [Pexels](https://www.pexels.com/license/), downloaded 2026-12-04 at 1920×1080. They are for internal testing only: don't publish annotated versions of them, because the Pexels licence doesn't allow showing identifiable people in a bad light.

The `.mp4` files are not committed; this list is.

| File | Source | fps |
|---|---|---|
| `pexels-8449543-hd_1920_1080_25fps.mp4` | [Employees Busy Working in the Office](https://www.pexels.com/video/employees-busy-working-in-the-office-8449543/) | 25 |
| `pexels-14084529-hd_1920_1080_25fps.mp4` | [Employees Working in Office](https://www.pexels.com/video/employees-working-in-office-14084529/) | 25 |
| `pexels-7581202-hd_1920_1080_30fps.mp4` | [People Working on Office using Computer](https://www.pexels.com/video/people-working-on-office-using-computer-7581202/) | 30 |
| `pexels-8201293-hd_1920_1080_25fps.mp4` | [People Working in an Office](https://www.pexels.com/video/people-working-in-an-office-8201293/) | 25 |
| `pexels-6773475-hd_1920_1080_30fps.mp4` | [People Working in an Office](https://www.pexels.com/video/people-working-in-an-office-6773475/) | 30 |
| `pexels-3253209-hd_1920_1080_25fps.mp4` | [A Woman Using Her Cellphone While Seated In Front Of A Computer](https://www.pexels.com/video/a-woman-using-her-cellphone-while-seated-in-front-of-a-computer-3253209/) | 25 |
| `pexels-9883925-hd_1920_1080_30fps.mp4` | [Man Sitting Down at Desk with Computer](https://www.pexels.com/video/man-sitting-down-at-desk-with-computer-9883925/) | 30 |

To download them again, run this in PowerShell from the `samples` folder:

```powershell
$files = "8449543-hd_1920_1080_25fps", "14084529-hd_1920_1080_25fps", "7581202-hd_1920_1080_30fps", "8201293-hd_1920_1080_25fps", "6773475-hd_1920_1080_30fps", "3253209-hd_1920_1080_25fps", "9883925-hd_1920_1080_30fps"
foreach ($f in $files) { $id = $f.Split("-")[0]; Invoke-WebRequest "https://videos.pexels.com/video-files/$id/$f.mp4" -OutFile "pexels-$f.mp4" }
```
