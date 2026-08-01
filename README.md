# Telegram JD-Resume Analyzer Bot

This project is a Telegram bot where users can:

- Upload one Job Description (JD) directly in chat (text/PDF/DOCX/TXT)
- Upload multiple resumes directly in chat (PDF/DOCX/TXT)
- Get JD-vs-resume matching report, missing skills, and improvements
- Ask custom questions and extract relevant points from uploaded documents

No external upload links are needed. Everything is inside the bot flow.

Scoring is on a strict 0-100 scale using:
- 70% text similarity (JD vs resume content)
- 30% JD skill coverage (matched JD skills / total JD skills)

## Setup

1. Create a Telegram bot using BotFather and get token.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Set environment variable:

```bash
set TELEGRAM_BOT_TOKEN=your_bot_token_here
```

4. Run:

```bash
python main.py
```

## Deploy on Render (Worker)

This project includes [render.yaml](</C:/Users/gopal/OneDrive/Desktop/HASHIRA HACK-BOT/render.yaml>) and [runtime.txt](</C:/Users/gopal/OneDrive/Desktop/HASHIRA HACK-BOT/runtime.txt>) for deployment.

1. Push project to GitHub.
2. In Render, create **New +** -> **Blueprint**.
3. Select your GitHub repo.
4. Render will detect [render.yaml](</C:/Users/gopal/OneDrive/Desktop/HASHIRA HACK-BOT/render.yaml>) and create a Python worker.
5. In Render service settings, add environment variable:
   - `TELEGRAM_BOT_TOKEN` = your BotFather token
6. Deploy and keep worker running.

After deployment, open Telegram and send `/start` to your bot.

## Bot Commands

- `/start` - start fresh session
- `/setjd` - set JD mode, then send JD text/file
- `/addresumes` - resume mode, then send one/multiple resume files
- `/listresumes` - show uploaded resumes with index
- `/clearresumes` - clear all uploaded resumes (keeps JD)
- `/removeresume <index or file_name>` - remove one specific resume
- `/analyze` - generate full analysis report
- `/ask <question>` - ask anything from uploaded JD + resumes
- `/reset` - clear current session data

## Supported Formats

- JD: text message, PDF, DOCX, TXT
- Resume: PDF, DOCX, TXT
