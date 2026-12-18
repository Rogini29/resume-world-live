from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse
from pypdf import PdfReader
from docx import Document
import os
import shutil
import re
import io
import csv

app = FastAPI(title="Resume World | AI Recruitment Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

candidates_db = []

def extract_text_from_file(file_path: str, filename: str) -> str:
    if filename.endswith(".pdf"):
        reader = PdfReader(file_path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        document = Document(file_path)
        return "\n".join(paragraph.text for paragraph in document.paragraphs)

@app.get("/", response_class=HTMLResponse)
def home():
    html_path = os.path.join("templates", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Welcome to Resume World!</h1>"

@app.get("/candidates")
def get_candidates():
    total = len(candidates_db)
    shortlisted = [c for c in candidates_db if c["status"] == "Shortlisted"]
    return {
        "total_resumes": total,
        "shortlisted_count": len(shortlisted),
        "candidates": candidates_db
    }

@app.post("/analyze-resume")
async def analyze_resume(
    candidate_name: str = Form(...),
    job_role: str = Form(...),
    experience: str = Form(...),
    job_description: str = Form(...),
    file: UploadFile = File(...)
):
    filename = file.filename.lower()

    if not filename.endswith((".pdf", ".docx")):
        raise HTTPException(
            status_code=400,
            detail="Only PDF and DOCX files are allowed"
        )

    file_path = os.path.join(UPLOAD_FOLDER, os.path.basename(filename))

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        resume_text = extract_text_from_file(file_path, filename)

        stop_words = {
            "and", "the", "for", "with", "you", "are", "that", "this",
            "from", "have", "will", "your", "our", "work", "experience",
            "skills", "required", "knowledge", "using", "ability", "good",
            "strong", "team", "role", "job", "looking", "candidate", "must"
        }

        jd_words = set(re.findall(r"\b[a-zA-Z0-9+#.-]{2,}\b", job_description.lower())) - stop_words
        resume_words = set(re.findall(r"\b[a-zA-Z0-9+#.-]{2,}\b", resume_text.lower()))

        if not jd_words:
            raise HTTPException(status_code=400, detail="Job description is too short")

        matched_keywords = sorted(list(jd_words.intersection(resume_words)))
        missing_keywords = sorted(list(jd_words - resume_words))
        match_score = round((len(matched_keywords) / len(jd_words)) * 100, 2)
        status = "Shortlisted" if match_score >= 60 else "Needs Review"

        record = {
            "candidate_name": candidate_name,
            "job_role": job_role,
            "experience": experience,
            "filename": file.filename,
            "score": match_score,
            "status": status,
            "matched_skills": matched_keywords,
            "missing_skills": missing_keywords[:15]
        }
        candidates_db.insert(0, record)

        return {
            "candidate_name": candidate_name,
            "job_role": job_role,
            "experience": experience,
            "filename": file.filename,
            "match_score": f"{match_score}%",
            "numeric_score": match_score,
            "status": status,
            "matched_skills": matched_keywords,
            "missing_skills": missing_keywords[:15]
        }

    except HTTPException as he:
        raise he
    except Exception:
        raise HTTPException(status_code=400, detail="Unable to analyze resume")
    finally:
        await file.close()

@app.get("/download-report")
def download_report():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Candidate Name", "Job Role", "Experience", "Resume File", "Match Score (%)", "Status", "Matched Skills"])
    for c in candidates_db:
        writer.writerow([
            c["candidate_name"],
            c["job_role"],
            c["experience"],
            c["filename"],
            c["score"],
            c["status"],
            ", ".join(c["matched_skills"])
        ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=Resume_World_Report.csv"}
    )