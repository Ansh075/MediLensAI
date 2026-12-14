import io, re
import fitz, pytesseract
from PIL import Image
from fastapi import FastAPI, UploadFile, HTTPException
from fastapi.responses import FileResponse

app = FastAPI(title="MediLens AI")

# Starter definitions: NOT yet verified by a medical reviewer.
TERMS = {
    "haemoglobin": "Protein in red blood cells that carries oxygen.",
    "hemoglobin": "Protein in red blood cells that carries oxygen.",
    "wbc": "White blood cells, which help fight infection.",
    "platelet": "Small cells that help blood to clot.",
    "cholesterol": "A fat-like substance in the blood.",
    "triglyceride": "A type of fat in the blood.",
    "creatinine": "A waste product filtered by the kidneys.",
    "tsh": "A hormone that controls the thyroid gland.",
    "bilirubin": "A yellow pigment processed by the liver.",
    "glucose": "Sugar in the blood.",
    "vitamin d": "A vitamin important for bones.",
}
NUM = r"\d+(?:\.\d+)?"
ROW = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9 ()./%-]*?)\s*[:\s]\s*(?P<value>{NUM})\s+"
    rf"(?:(?:H|L|HIGH|LOW)\s+)?(?P<unit>\S*?)\s*"
    rf"(?:(?P<low>{NUM})\s*(?:-|–|to)\s*(?P<high>{NUM})|(?P<op>[<>])\s*(?P<limit>{NUM}))?\s*$")

def analyse(line):
    line = re.sub(r"(?<=\d),(?=\d)", "", line.strip())
    m = ROW.match(line)
    if not m or not (m["unit"] or m["low"] or m["op"]):
        return None
    v = float(m["value"])
    status, ref = "Not determined", "Not available"
    if m["low"]:
        lo, hi = float(m["low"]), float(m["high"])
        ref = f'{m["low"]} - {m["high"]}'
        status = "Low" if v < lo else "High" if v > hi else "Normal"
    elif m["op"]:
        lim, ref = float(m["limit"]), m["op"] + " " + m["limit"]
        if m["op"] == "<":
            status = "Normal" if v < lim else "High"
        else:
            status = "Normal" if v > lim else "Low"
    name = m["name"].strip()
    meaning = next((d for k, d in TERMS.items() if re.search(rf"\b{k}", name.lower())),
                   "No definition in the dictionary yet.")
    step = {"Normal": "Within the range on your report.",
            "Not determined": "Interpretation is limited: no reference range was read."
            }.get(status, "Outside the report's range. Discuss this with your doctor.")
    return dict(name=name, value=m["value"], unit=m["unit"], range=ref,
                status=status, meaning=meaning, next_step=step)

def ocr(img):
    return pytesseract.image_to_string(img, config="--psm 6")

def extract(data, filename):
    if not filename.lower().endswith(".pdf"):
        return ocr(Image.open(io.BytesIO(data))).splitlines()
    lines = []
    for page in fitz.open(stream=data, filetype="pdf"):
        words = page.get_text("words")
        if not words:  # scanned page
            pix = page.get_pixmap(dpi=250)
            lines += ocr(Image.open(io.BytesIO(pix.tobytes("png")))).splitlines()
            continue
        rows = []  # group words that share a height into one table row
        for w in sorted(words, key=lambda w: (w[1], w[0])):
            if not rows or abs(w[1] - rows[-1][0]) > 4:
                rows.append((w[1], []))
            rows[-1][1].append(w)
        lines += [" ".join(w[4] for w in sorted(r)) for _, r in rows]
    return lines

@app.get("/")
def home():
    return FileResponse("index.html")

@app.post("/analyse")
async def upload(file: UploadFile):
    if not file.filename.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")):
        raise HTTPException(400, "Upload a PDF, JPG or PNG file.")
    data = await file.read(10_000_001)
    if len(data) > 10_000_000:
        raise HTTPException(400, "File is larger than 10 MB.")
    try:
        lines = extract(data, file.filename)
    except Exception:
        raise HTTPException(400, "The file could not be read.")
    results, unread = [], []
    for line in lines:
        row = analyse(line)
        if row:
            results.append(row)
        elif re.search(r"\d", line):
            unread.append(line.strip())
    return {"results": results, "unread": unread}
