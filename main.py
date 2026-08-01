import logging
import math
import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from docx import Document
from PyPDF2 import PdfReader
from telegram import BotCommand, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)


logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

SKILL_KEYWORDS = {
    "python",
    "java",
    "javascript",
    "typescript",
    "node.js",
    "react",
    "angular",
    "vue",
    "django",
    "flask",
    "fastapi",
    "spring",
    "sql",
    "mysql",
    "postgresql",
    "mongodb",
    "redis",
    "aws",
    "azure",
    "gcp",
    "docker",
    "kubernetes",
    "git",
    "rest",
    "graphql",
    "machine learning",
    "deep learning",
    "nlp",
    "data analysis",
    "pandas",
    "numpy",
    "ci/cd",
    "linux",
    "microservices",
    "system design",
}

STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "are",
    "you",
    "from",
    "have",
    "has",
    "was",
    "will",
    "your",
    "our",
    "their",
    "they",
    "but",
    "not",
    "all",
    "any",
    "can",
    "also",
    "into",
    "out",
    "about",
    "more",
    "years",
    "year",
    "work",
    "role",
    "job",
}

MAX_TELEGRAM_MSG = 3900


@dataclass
class ResumeData:
    file_name: str
    text: str
    email: Optional[str] = None
    phone: Optional[str] = None
    experience_years: Optional[str] = None
    match_score: float = 0.0
    semantic_score: float = 0.0
    skill_coverage_score: float = 0.0
    matched_skills: List[str] = field(default_factory=list)
    missing_skills: List[str] = field(default_factory=list)
    improvements: List[str] = field(default_factory=list)


@dataclass
class UserSession:
    mode: str = "idle"  # idle|set_jd|add_resumes
    jd_file_name: Optional[str] = None
    jd_text: Optional[str] = None
    resumes: List[ResumeData] = field(default_factory=list)
    last_report: Optional[str] = None


SESSIONS: Dict[int, UserSession] = {}


def get_session(user_id: int) -> UserSession:
    if user_id not in SESSIONS:
        SESSIONS[user_id] = UserSession()
    return SESSIONS[user_id]


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> List[str]:
    return [
        t
        for t in re.findall(r"[a-zA-Z0-9\+\#\.\/]+", text.lower())
        if len(t) > 2 and t not in STOPWORDS
    ]


def cosine_similarity(text_a: str, text_b: str) -> float:
    tokens_a = Counter(tokenize(text_a))
    tokens_b = Counter(tokenize(text_b))
    if not tokens_a or not tokens_b:
        return 0.0
    common = set(tokens_a.keys()) & set(tokens_b.keys())
    numerator = sum(tokens_a[t] * tokens_b[t] for t in common)
    norm_a = math.sqrt(sum(v * v for v in tokens_a.values()))
    norm_b = math.sqrt(sum(v * v for v in tokens_b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return numerator / (norm_a * norm_b)


def extract_skills(text: str) -> List[str]:
    lower = text.lower()
    found = []
    for skill in SKILL_KEYWORDS:
        if re.search(rf"\b{re.escape(skill)}\b", lower):
            found.append(skill)
    return sorted(found)


def extract_email(text: str) -> Optional[str]:
    match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    return match.group(0) if match else None


def extract_phone(text: str) -> Optional[str]:
    match = re.search(r"(\+?\d[\d\-\s]{8,}\d)", text)
    return match.group(0).strip() if match else None


def extract_experience(text: str) -> Optional[str]:
    matches = re.findall(r"(\d{1,2})\+?\s*(?:years|yrs)\s*(?:of)?\s*experience", text.lower())
    if not matches:
        matches = re.findall(r"experience\s*[:\-]?\s*(\d{1,2})\+?\s*(?:years|yrs)", text.lower())
    if matches:
        top = max(int(v) for v in matches)
        return f"{top}+ years"
    return None


def analyze_resume(jd_text: str, resume: ResumeData) -> ResumeData:
    jd_skills = set(extract_skills(jd_text))
    resume_skills = set(extract_skills(resume.text))
    semantic_score = round(min(100.0, max(0.0, cosine_similarity(jd_text, resume.text) * 100)), 2)
    matched = sorted(jd_skills & resume_skills)
    missing = sorted(jd_skills - resume_skills)

    if jd_skills:
        skill_coverage_score = round((len(matched) / len(jd_skills)) * 100, 2)
    else:
        skill_coverage_score = semantic_score

    # Final score blends textual similarity and explicit JD skill coverage.
    score = round((0.7 * semantic_score) + (0.3 * skill_coverage_score), 2)

    improvements: List[str] = []
    if not resume.email:
        improvements.append("Add a professional email in the resume header.")
    if not resume.phone:
        improvements.append("Add a reachable phone number.")
    if missing:
        improvements.append(
            "Bridge key JD gaps with proof points or projects for: "
            + ", ".join(missing[:8])
            + ("..." if len(missing) > 8 else "")
        )
    if len(tokenize(resume.text)) < 180:
        improvements.append("Expand resume content with measurable achievements and impact.")
    if not re.search(r"\b(project|achievement|improved|reduced|increased|built)\b", resume.text.lower()):
        improvements.append("Add quantified achievements (impact %, scale, time savings).")

    resume.match_score = score
    resume.semantic_score = semantic_score
    resume.skill_coverage_score = skill_coverage_score
    resume.matched_skills = matched
    resume.missing_skills = missing
    resume.improvements = improvements
    return resume


def rank_sentences(context: str, question: str, top_n: int = 3) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+", context)
    q_tokens = set(tokenize(question))
    scored: List[Tuple[int, str]] = []
    for sentence in sentences:
        s_tokens = set(tokenize(sentence))
        overlap = len(q_tokens & s_tokens)
        if overlap > 0:
            scored.append((overlap, sentence.strip()))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in scored[:top_n]]


async def send_long_message(update: Update, text: str) -> None:
    for i in range(0, len(text), MAX_TELEGRAM_MSG):
        await update.message.reply_text(text[i : i + MAX_TELEGRAM_MSG])


def parse_document(file_path: str, file_name: str) -> str:
    lower = file_name.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(file_path)
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if lower.endswith(".docx"):
        doc = Document(file_path)
        return "\n".join(p.text for p in doc.paragraphs)
    if lower.endswith(".txt"):
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    raise ValueError("Unsupported file format. Please upload PDF, DOCX, or TXT.")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    SESSIONS[user_id] = UserSession()
    text = (
        "👋 *JD & Resume Analyzer Bot*\n\n"
        "Everything happens inside this Telegram bot.\n\n"
        "1. Use /setjd and send JD (text/PDF/DOCX/TXT)\n"
        "2. Use /addresumes and send multiple resumes\n"
        "3. Use /listresumes to see uploaded resumes\n"
        "4. Use /removeresume <index or file_name> to remove one resume\n"
        "5. Use /clearresumes to clear all resumes\n"
        "6. Use /analyze for full report\n"
        "7. Use /ask <question> for custom Q&A"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start(update, context)


async def set_jd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    session.mode = "set_jd"
    await update.message.reply_text("Send the Job Description now (plain text or file).")


async def add_resumes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    session.mode = "add_resumes"
    await update.message.reply_text("Send one or multiple resume files now (PDF/DOCX/TXT).")


async def list_resumes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    if not session.resumes:
        await update.message.reply_text("No resumes uploaded yet.")
        return
    lines = ["Uploaded resumes:"]
    for idx, resume in enumerate(session.resumes, start=1):
        lines.append(f"{idx}. {resume.file_name}")
    await update.message.reply_text("\n".join(lines))


async def clear_resumes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    removed_count = len(session.resumes)
    session.resumes = []
    session.last_report = None
    await update.message.reply_text(f"Cleared {removed_count} resume(s). JD is kept.")


async def remove_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    if not session.resumes:
        await update.message.reply_text("No resumes uploaded yet.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /removeresume <index or file_name>")
        return

    query = " ".join(context.args).strip()
    removed: Optional[ResumeData] = None
    if query.isdigit():
        idx = int(query)
        if idx < 1 or idx > len(session.resumes):
            await update.message.reply_text(
                f"Invalid index. Use /listresumes to see valid indexes (1-{len(session.resumes)})."
            )
            return
        removed = session.resumes.pop(idx - 1)
    else:
        for i, resume in enumerate(session.resumes):
            if resume.file_name.lower() == query.lower():
                removed = session.resumes.pop(i)
                break
        if not removed:
            await update.message.reply_text(
                "Resume not found by that name. Use exact file name from /listresumes."
            )
            return

    session.last_report = None
    await update.message.reply_text(
        f"Removed resume: {removed.file_name}\nRemaining: {len(session.resumes)}",
    )


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    SESSIONS[update.effective_user.id] = UserSession()
    await update.message.reply_text("Session reset. Use /setjd to begin again.")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    if session.mode != "set_jd":
        await update.message.reply_text("Use /setjd before sending JD text.")
        return
    session.jd_text = normalize_text(update.message.text or "")
    session.jd_file_name = "JD (typed text)"
    session.mode = "idle"
    await update.message.reply_text("✅ JD captured. Now use /addresumes to upload resumes.")


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    if session.mode not in {"set_jd", "add_resumes"}:
        await update.message.reply_text("Use /setjd or /addresumes before uploading files.")
        return

    doc = update.message.document
    if not doc:
        return

    suffix = os.path.splitext(doc.file_name or "")[1]
    temp_path = None
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
            temp_path = temp.name
        await tg_file.download_to_drive(custom_path=temp_path)
        extracted = normalize_text(parse_document(temp_path, doc.file_name or "uploaded_file"))
        if not extracted:
            await update.message.reply_text(f"Could not extract readable text from {doc.file_name}.")
            return

        if session.mode == "set_jd":
            session.jd_text = extracted
            session.jd_file_name = doc.file_name
            session.mode = "idle"
            await update.message.reply_text(
                f"✅ JD saved from {doc.file_name}. Now use /addresumes.",
            )
            return

        resume = ResumeData(
            file_name=doc.file_name or "resume",
            text=extracted,
            email=extract_email(extracted),
            phone=extract_phone(extracted),
            experience_years=extract_experience(extracted),
        )
        session.resumes.append(resume)
        await update.message.reply_text(
            f"📄 Added resume {resume.file_name} (total: {len(session.resumes)}).",
        )
    except ValueError as ve:
        await update.message.reply_text(str(ve))
    except Exception as ex:
        logger.exception("Document handling failed")
        await update.message.reply_text(f"Failed to process file: {ex}")
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


async def analyze(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    if not session.jd_text:
        await update.message.reply_text("Please set JD first with /setjd.")
        return
    if not session.resumes:
        await update.message.reply_text("Please upload at least one resume using /addresumes.")
        return

    analyzed: List[ResumeData] = [analyze_resume(session.jd_text, r) for r in session.resumes]
    analyzed.sort(key=lambda r: r.match_score, reverse=True)

    lines = [
        "📊 JD vs Resume Analysis",
        f"JD Source: {session.jd_file_name or 'N/A'}",
        f"Total resumes: {len(analyzed)}",
        "",
    ]
    for idx, item in enumerate(analyzed, start=1):
        lines.extend(
            [
                f"{idx}. {item.file_name}",
                f"- Match Score: {item.match_score}/100",
                f"- Semantic Similarity: {item.semantic_score}/100",
                f"- JD Skill Coverage: {item.skill_coverage_score}/100",
                f"- Email: {item.email or 'Not found'}",
                f"- Phone: {item.phone or 'Not found'}",
                f"- Experience: {item.experience_years or 'Not detected'}",
                f"- Matched Skills: {', '.join(item.matched_skills[:10]) or 'None'}",
                f"- Missing Skills: {', '.join(item.missing_skills[:10]) or 'None'}",
                "- Improvements:",
            ]
        )
        if item.improvements:
            lines.extend([f"  • {suggestion}" for suggestion in item.improvements])
        else:
            lines.append("  • Resume looks strongly aligned to JD.")
        lines.append("")

    report = "\n".join(lines)
    session.last_report = report
    await send_long_message(update, report)


async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    if not session.jd_text or not session.resumes:
        await update.message.reply_text("Please upload JD and resumes first, then run /analyze.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /ask <your question>")
        return

    question = " ".join(context.args)
    lower_q = question.lower()
    analyzed = [analyze_resume(session.jd_text, r) for r in session.resumes]
    analyzed.sort(key=lambda r: r.match_score, reverse=True)

    if "best" in lower_q or "top" in lower_q:
        best = analyzed[0]
        response = (
            f"Top matching candidate: {best.file_name} with {best.match_score}/100 score.\n"
            f"Key matched skills: {', '.join(best.matched_skills[:8]) or 'None'}"
        )
        await update.message.reply_text(response)
        return

    if "improvement" in lower_q or "improve" in lower_q:
        lines = ["Improvement suggestions by resume:"]
        for r in analyzed:
            lines.append(f"\n{r.file_name}")
            if r.improvements:
                lines.extend([f"• {i}" for i in r.improvements])
            else:
                lines.append("• Already well aligned.")
        await send_long_message(update, "\n".join(lines))
        return

    combined_context = session.jd_text + "\n" + "\n".join(r.text for r in analyzed)
    excerpts = rank_sentences(combined_context, question, top_n=4)
    if excerpts:
        response = "Extracted answer context:\n" + "\n".join([f"• {e}" for e in excerpts])
    else:
        response = (
            "I could not find direct evidence in the uploaded JD/resumes for that question. "
            "Try asking about skills, match score, contact details, or improvement areas."
        )
    await send_long_message(update, response)


async def post_init(app: Application) -> None:
    commands = [
        BotCommand("start", "Start bot and show usage"),
        BotCommand("help", "Show all commands"),
        BotCommand("setjd", "Upload or type Job Description"),
        BotCommand("addresumes", "Upload one or more resumes"),
        BotCommand("listresumes", "List uploaded resumes"),
        BotCommand("removeresume", "Remove resume by index or file name"),
        BotCommand("clearresumes", "Remove all uploaded resumes"),
        BotCommand("analyze", "Analyze JD vs all resumes"),
        BotCommand("ask", "Ask custom question on uploaded data"),
        BotCommand("reset", "Reset current session"),
    ]
    await app.bot.set_my_commands(commands)


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set.")

    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("setjd", set_jd))
    app.add_handler(CommandHandler("addresumes", add_resumes))
    app.add_handler(CommandHandler("listresumes", list_resumes))
    app.add_handler(CommandHandler("clearresumes", clear_resumes))
    app.add_handler(CommandHandler("removeresume", remove_resume))
    app.add_handler(CommandHandler("analyze", analyze))
    app.add_handler(CommandHandler("ask", ask))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.run_polling()


if __name__ == "__main__":
    main()
