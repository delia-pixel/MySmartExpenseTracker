## Installation and Setup

### 1. Extract the Project

Extract the submitted ZIP file and open the project folder in Visual Studio Code.

### 2. Install Dependencies

Python 3 is installed, then run:

```bash
pip install flask pandas plotly pillow pytesseract matplotlib notebook
```

## 3. Database

The application uses SQLite to store financial transactions,
accounts, and categories. The submitted database contains
existing records for demonstration purposes.


### 4. Configure Tesseract OCR (Optional)

The receipt scanning functionality requires Tesseract OCR to be installed separately.

The application is configured to use the following default Windows installation path:

```text
C:\Program Files\Tesseract-OCR\tesseract.exe
```

If Tesseract is installed in a different location, update the
path in `receipt_ocr.py` or configure the `TESSERACT_CMD`
environment variable.

All other application functionalities can be used without
installing the Tesseract OCR engine.

### 5. Run the Application

From the project root directory, execute:

```bash
python app.py
```

### 6. Access the Application

Open a web browser and navigate to:

http://127.0.0.1:5000

