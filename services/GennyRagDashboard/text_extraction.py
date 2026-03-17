"""
text_extraction.py - MIME type-based text extraction for RAG dashboard
Supports: PDF, DOCX, XLSX, TXT, JSON, HTML
"""
import os
import json
import mimetypes
from typing import Optional

def extract_text(file_path: str, mime_type: str = None) -> str:
    """
    Extract text from a file based on its MIME type.
    
    Args:
        file_path: Full path to the file
        mime_type: MIME type string (e.g., 'application/pdf'). If None, inferred from filename.
    
    Returns:
        Extracted text (up to 100KB) or error message
    """
    if not os.path.exists(file_path):
        return f"[File not found: {file_path}]"
    
    if mime_type is None:
        mime_type, _ = mimetypes.guess_type(file_path)
        mime_type = mime_type or "application/octet-stream"
    
    try:
        # Plain text files
        if mime_type in ["text/plain", "text/markdown", "application/json"]:
            return extract_text_plain(file_path)
        
        # PDF
        elif mime_type == "application/pdf":
            return extract_text_pdf(file_path)
        
        # DOCX
        elif mime_type in ["application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                           "application/msword"]:
            return extract_text_docx(file_path)
        
        # XLSX
        elif mime_type in ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           "application/vnd.ms-excel"]:
            return extract_text_xlsx(file_path)
        
        # HTML
        elif mime_type in ["text/html", "application/xhtml+xml"]:
            return extract_text_html(file_path)
        
        # Fallback to text read
        else:
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    return f.read(102400)  # 100KB max
            except:
                return "[Preview not available for this file type]"
    
    except Exception as e:
        return f"[Error extracting text: {str(e)}]"


def extract_text_plain(file_path: str) -> str:
    """Extract text from plain text file."""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read(102400)
    except:
        return "[Failed to read text file]"


def extract_text_pdf(file_path: str) -> str:
    """Extract text from PDF using pypdf."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(file_path)
        text = []
        for page_num, page in enumerate(reader.pages[:50]):  # First 50 pages
            text.append(page.extract_text())
        return "\n".join(text)[:102400]  # 100KB max
    except ImportError:
        return "[PDF extraction requires pypdf library]"
    except Exception as e:
        return f"[PDF extraction failed: {str(e)}]"


def extract_text_docx(file_path: str) -> str:
    """Extract text from DOCX using python-docx."""
    try:
        from docx import Document
        doc = Document(file_path)
        text = []
        for para in doc.paragraphs:
            if para.text.strip():
                text.append(para.text)
        return "\n".join(text)[:102400]  # 100KB max
    except ImportError:
        return "[DOCX extraction requires python-docx library]"
    except Exception as e:
        return f"[DOCX extraction failed: {str(e)}]"


def extract_text_xlsx(file_path: str) -> str:
    """Extract text from XLSX using openpyxl or pandas."""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(file_path)
        text = []
        for sheet_name in wb.sheetnames[:10]:  # First 10 sheets
            ws = wb[sheet_name]
            text.append(f"\n=== Sheet: {sheet_name} ===\n")
            for row in ws.iter_rows(values_only=True):
                if any(cell for cell in row):
                    text.append("\t".join(str(cell or "") for cell in row))
        return "\n".join(text)[:102400]  # 100KB max
    except ImportError:
        try:
            import pandas as pd
            xls = pd.ExcelFile(file_path)
            text = []
            for sheet in xls.sheet_names[:10]:
                df = pd.read_excel(file_path, sheet_name=sheet)
                text.append(f"\n=== Sheet: {sheet} ===\n")
                text.append(df.to_string())
            return "\n".join(text)[:102400]
        except:
            return "[XLSX extraction requires openpyxl or pandas library]"
    except Exception as e:
        return f"[XLSX extraction failed: {str(e)}]"


def extract_text_html(file_path: str) -> str:
    """Extract text from HTML using BeautifulSoup."""
    try:
        from bs4 import BeautifulSoup
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            soup = BeautifulSoup(f.read(), 'html.parser')
            # Remove script and style tags
            for script in soup(["script", "style"]):
                script.decompose()
            text = soup.get_text()
            # Clean whitespace
            lines = (line.strip() for line in text.splitlines())
            return "\n".join(lines)[:102400]
    except ImportError:
        return "[HTML extraction requires beautifulsoup4 library]"
    except Exception as e:
        return f"[HTML extraction failed: {str(e)}]"
