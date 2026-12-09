# Troubleshooting

If none of this helps, send Betel's developer (or a new Claude session) the file
`%LOCALAPPDATA%\VisionAI\data\logs\application.log` (from source: `data/logs/application.log`)
and a screenshot. **Never send API keys** — the log does not contain them.

## Starting the app

| Problem | What to do |
|---|---|
| "Windows protected your PC" | The app is not code-signed yet. **More info → Run anyway**. |
| Black window opens and closes at once | Open a Command Prompt in the `VisionAI` folder and run `VisionAI.exe --self-check`; it lists what is missing. Re-download the zip and *Extract All* (don't run it from inside the zip). |
| Browser doesn't open | Look in the black window for the address (`http://127.0.0.1:12000` or the next port up to 12049) and open it yourself. |
| "No free port found between 12000 and 12049" | Close other copies of VisionAI (Task Manager → VisionAI.exe). |
| From source: `ffmpeg not found` | Install ffmpeg (`winget install Gyan.FFmpeg`), open a new terminal. |

## Projects and analysis

| Problem | What to do |
|---|---|
| Folder has videos but nothing appears | Check the file type is supported (`.mp4 .mov .mkv .webm .avi .m4v .flv`). Press **Index footage** on *Media*. Folders named `exports`, `.cache`, `.tmp` are skipped on purpose. |
| Analysis is very slow | Normal on a small laptop the first time (models download ~640 MB once, speech-to-text is the slowest step). A free Groq key makes speech much faster. Only one heavy job runs at a time. |
| Video stuck or failed | If the app was closed mid-job, the job restarts by itself on the next start (press **Run analysis jobs** to nudge it). A *failed* analysis shows its error under the jobs list with a **Retry** button (or open the video → **Analyze / retry**; **Analyze again from scratch** redoes every step). Send the log if it keeps failing. |
| Player in the editor stays black / "can't play this format" | Browsers play H.264/VP9/AV1 but not every camera format (e.g. HEVC/H.265, ProRes). Use **Exact preview** — it renders a playable version. The final render is not affected. |
| Clean-up cuts a word too early or too late | Videos analysed before 9 Dec 2026 have estimated word times — press **Analyze again from scratch** on the video for exact ones. Untick any cut you don't want before **Apply**; **Undo** and **Reset to AI edit** always work. |
| "What VisionAI sees" is very basic | Offline tags are simple. Add a free Gemini key in Settings for real descriptions, then re-analyse. |
| Accented / non-English folder names | Supported (tested with names like `Bété` and `vidéos à monter`). If one fails, send the log. |

## AI keys

| Problem | What to do |
|---|---|
| Asked for an API key | Keys are optional. Everything works offline; keys only improve results. Paste them in **Settings** only — never in a chat. |
| **Test** fails | Copy the key again without spaces. Gemini keys come from aistudio.google.com/apikey, Groq keys from console.groq.com/keys. |
| "limit reached" / slower suddenly | Free tiers have per-minute and per-day limits. VisionAI waits, retries and falls back to offline models; answers are cached so nothing is sent twice. |

## Exports

| Problem | What to do |
|---|---|
| Resolve says media offline after importing the XML | In Resolve, select the clips → right-click → *Relink selected clips* → choose your footage folder. (Not yet tested on a real Resolve — please report what you see.) |
| Render looks different from preview | The grading preview is a single frame and the editor's player shows the raw clips; renders use the saved grade — press **Save grade**, or use **Exact preview** in the editor to see the real result. |
| CapCut can't open the pack | That's expected: CapCut cannot import project files. Open CapCut, import the numbered clips in order, follow `HOW_TO_USE_IN_CAPCUT.txt`. |

## Posting

See [POSTING_SETUP.md](POSTING_SETUP.md) for setup. Common issues:

| Problem | What to do |
|---|---|
| "redirect_uri mismatch" on sign-in | The address in your developer app must be exactly `http://localhost:12000/api/publish/oauth/<platform>/callback`, and VisionAI must be running on port **12000** when you connect (close other copies). |
| YouTube video won't go Public | Expected until your Google project passes Google's free API audit; until then uploads are locked to Private. |
| TikTok post only visible to me | Expected until your TikTok app passes TikTok's review (unaudited apps can only post privately). |
| Instagram account not listed | It must be a professional (Creator/Business) account linked to your Facebook Page. Personal profiles use assisted posting. |
| Google asks me to sign in again every week | Normal while your Google app is in *Testing* mode. |
| Scheduled post didn't go out on time | Posts other than YouTube-Public are sent by VisionAI itself, so it must be running at that time. It goes out as soon as you open VisionAI again. |
| **Results**: "not allowed" / 403 | Enable the **YouTube Analytics API** in your Google project and press Disconnect → Connect for YouTube in Settings ([setup](POSTING_SETUP.md#results-youtube-analytics)). |
| **Results**: no numbers yet | YouTube needs a day or two after publishing; private videos with few views may show little. |
| Post was interrupted | VisionAI never repeats an interrupted post by itself (to avoid double posts). Check the platform; post again if it isn't there. |
