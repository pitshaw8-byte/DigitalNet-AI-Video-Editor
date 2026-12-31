# DigitalNet AI Video Editor

**v2.6.3 · Windows x64 · Python 3.11 · မြန်မာ / English**

Turn a long video into narrated, subtitled MP4 episodes. Choose the frame, review Burmese speech against captions, and export individual parts from a browser on your own Windows PC.

ဗီဒီယိုအရှည်ကို မြန်မာအသံနဲ့ စာတန်းထည့်ပြီး အပိုင်းလိုက် ထုတ်နိုင်ပါတယ်။ အသံနဲ့ စာတန်း ကိုက်ညီမှုကို မထုတ်ခင် စက္ကန့် ၂၀ စီ ဖွင့်စစ်နိုင်ပါတယ်။ ပြီးသွားတဲ့အပိုင်းတွေကို တစ်ပိုင်းချင်း ဒေါင်းလုဒ်လုပ်နိုင်ပါတယ်။

[မြန်မာလို စတင်အသုံးပြုရန်](#myanmar) · [Installation](#installation) · [Troubleshooting](#troubleshooting) · [Source ZIP](https://github.com/pitshaw8-byte/DigitalNet-AI-Video-Editor/archive/refs/heads/main.zip)

## Editing workflow

| Step | Controls |
| --- | --- |
| 1 · Choose a video | Preview a frame automatically, choose fit or full screen, and follow the active speaker in a portrait crop. |
| 2 · Voice and subtitles | Import MP3 or WAV narration, choose Thiha or Nilar through Edge TTS, or configure Azure Speech. Edit subtitle timing and review the result in 20-second segments. |
| 3 · Review and export | Check the layout, cover the original caption area, add branding, and render MP4 files. Resume a saved series after an interruption. |

New projects start with a 9:16 TikTok layout at 1080 × 1920 and 30 fps. Smart Mode uses 10-minute parts by default. Other choices include YouTube Shorts, landscape YouTube and custom layouts. Review AI-generated scripts, translations and speaker tracking before exporting.

<a id="myanmar"></a>
## မြန်မာလို စတင်အသုံးပြုရန်

၁။ Windows 64-bit မှာ Python 3.11၊ Microsoft Visual C++ x64 Runtime နဲ့ FFmpeg ကို ထည့်ပါ။ Command Prompt မှာ ffmpeg နဲ့ ffprobe နှစ်ခုလုံး ခေါ်လို့ရပါစေ။

၂။ **Code → Download ZIP** နှိပ်ပြီး ZIP ဖြည်ပါ။ ဖိုင်တွေရှိတဲ့ folder ထဲမှာ Command Prompt ဖွင့်ပြီး အောက်က အမိန့်တွေကို တစ်ကြောင်းချင်း လုပ်ပါ။

၃။ Editor ပွင့်လာရင် ဗီဒီယိုရွေးပါ။ ကိုယ်တိုင်သွင်းထားတဲ့ အသံဖိုင်သုံးချင်ရင် **Manual MP3 / WAV** ကို ရွေးပါ။ Edge TTS သုံးရင် စာသားကို အွန်လိုင်းအသံဝန်ဆောင်မှုဆီ ပို့မှာဖြစ်ပါတယ်။

၄။ အသံ၊ စာတန်းနဲ့ ဘောင်ကို Preview မှာ စစ်ပြီးမှ MP4 ထုတ်ပါ။ နောက်တစ်ခါ ဖွင့်ရင် **Launch_DigitalNet.bat** ကိုပဲ သုံးပါ။ အလုပ်လုပ်နေချိန်မှာ server window ကို ဖွင့်ထားပါ။

## Installation

Install 64-bit Python 3.11 with the Windows py launcher, the Microsoft Visual C++ x64 runtime and FFmpeg with ffprobe on PATH. Extract the source ZIP or clone this repository. In **Command Prompt** inside the extracted folder, run each command in order.

~~~bat
py -3.11 --version
ffmpeg -version
ffprobe -version
Setup_Windows.bat
Install_Reframe.bat
Install_Edge_Voice.bat
Launch_DigitalNet.bat
~~~

- **Setup** installs the AI dependencies. Allow time and disk space for PyTorch and model downloads.
- **Reframe** installs OpenCV and MediaPipe in runtime-local and verifies the Google Face Landmarker download against its SHA-256 digest. Install this for the default speaker tracking mode.
- **Edge Voice** is needed for the default online voice. You can skip it if you select manual narration instead.
- **Launch** opens [the local editor](http://127.0.0.1:57581/). This address works on the computer running the server. GitHub hosts the source code. Keep the launcher open until your render finishes.

### Optional services and data

| Feature | What to configure |
| --- | --- |
| Local text and vision models | Start Ollama on port 11434 and install the model selected in AI settings. Vision analysis needs a vision-capable model. |
| Azure Speech | Set SPEECH_KEY and SPEECH_REGION locally before launch. The provider receives the narration text. Usage may incur charges. |
| Manual recordings | Import your own narration to avoid sending text to a speech provider. |
| Saved work | Projects are stored in the projects folder by default. Back it up with your original media. DIGITALNET_PROJECTS overrides this location. |

Keep keys, recordings and project folders private. The repository excludes saved projects, local runtime libraries and rendered videos. Use media and voices you have permission to publish.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| Browser cannot connect | Run Launch_DigitalNet.bat again. Run Launch_DigitalNet.bat --check to check the running server. |
| Python missing | Verify py -3.11 --version and rerun Setup_Windows.bat. |
| Missing cv2 or face model | Run Install_Reframe.bat from the repository folder and check the download output. |
| Speech service unavailable | Check connectivity or select manual MP3 / WAV and import a recording. |
| Preview or export fails | Check the render log, verify both FFmpeg commands and confirm the source path still exists. |

## Development

Run **Run_Tests.bat** after installation. The suite covers project isolation, media probing, previews, subtitle layout, narration workflows, resumable exports and FFmpeg rendering with test fixtures. Mocked services do not establish live provider availability.

The Python server is in **app.py**, browser files are in **web/**, rendering is in **engine.py**, and multipart workflows are in **series.py** and **auto_series.py**. See the [older Burmese reference](README_MY.md) for additional workflows. Its v2.6.2 defaults differ from this release.

## Included assets

- [Noto Sans Myanmar license](assets/fonts/LICENSE-Noto.txt)
- [YuNet model license](assets/yunet-LICENSE.txt)
- [Google Face Landmarker model](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) is fetched separately during installation.
