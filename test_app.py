import fitz
from fastapi.testclient import TestClient
from main import app, analyse

c = TestClient(app)

def test_status():
    assert analyse("Haemoglobin 10.8 g/dL 12.0 - 15.0")["status"] == "Low"
    assert analyse("TSH 2.1 uIU/mL 0.4 - 4.0")["status"] == "Normal"
    assert analyse("Total Cholesterol 240 mg/dL < 200")["status"] == "High"

def test_missing_range():
    assert analyse("Creatinine 1.1 mg/dL")["status"] == "Not determined"

def test_bad_file():
    assert c.post("/analyse", files={"file": ("a.txt", b"x")}).status_code == 400
    assert c.post("/analyse", files={"file": ("a.pdf", b"")}).status_code == 400

def test_pdf_and_image():
    doc = fitz.open(); page = doc.new_page()
    for i, row in enumerate([("Haemoglobin", "10.8", "g/dL", "12.0 - 15.0"),
                             ("Platelet Count", "250000", "/cumm", "150000 - 410000")]):
        for x, t in zip((50, 220, 300, 380), row):
            page.insert_text((x, 80 + 25 * i), t, fontsize=12)
    for name, data in (("s.pdf", doc.tobytes()), ("s.png", page.get_pixmap(dpi=250).tobytes("png"))):
        got = c.post("/analyse", files={"file": (name, data)}).json()["results"]
        assert [g["status"] for g in got] == ["Low", "Normal"], (name, got)
    open("sample_report.pdf", "wb").write(doc.tobytes())
