# ReelShelf

Turn your Instagram saved-posts export into a searchable library, sorted into your own categories. Python, Streamlit and Gemini.

A personal project, not affiliated with or endorsed by Instagram or Meta.

## Set up (once)

1. Install Python 3.10 or newer from python.org.
2. Get a free Gemini API key at https://aistudio.google.com.
3. In a terminal, inside this folder:

Windows:

    py -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

Mac or Linux:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

## Run

    streamlit run app.py

A page opens in your browser. Paste your key, edit your categories, import your export,
filter to the part you want (for example one Instagram collection), then open
**Sort with AI** and press the sort button.

## Done ticks and backups

Tick **Done** on a card when you have finished with it. Switch between **To do**, **Done** and **All**.

**Export > Backup file** in the sidebar saves everything: sorting, descriptions, categories and ticks.
Import that file on any computer running Reelshelf to get it all back. Your API key is not in it.

## How videos get watched

The export holds links, not videos. There are two ways to supply one:

- Put a video file in the `videos/` folder, named after the post code.
  For `instagram.com/reel/AbC123/` the file is `videos/AbC123.mp4`.
- Or tick **Download videos from Instagram automatically**. Instagram's terms do not allow
  automated downloading, and it may block you. The app uses no login or cookies.

With no video, the app sorts from the caption and marks the post **caption only**.
With neither, it is marked **no content**.

## Good to know

- On Google's free tier, what you upload may be used to improve Google's products and may be
  seen by human reviewers. Use a paid key for anything private.
- Free limits are daily and per minute. When you hit one, run again later.
- Everything is stored on your computer in `library.db`.
- If downloads start failing, update the downloader: `pip install -U yt-dlp`.
