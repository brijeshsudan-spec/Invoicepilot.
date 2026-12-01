
import pymupdf


def extract_text_from_pdf(pdf_path):

    document = pymupdf.open(pdf_path)

    extracted_text = ""

    for page in document:
        extracted_text += page.get_text() + "\n"

    document.close()

    return extracted_text


if __name__ == "__main__":

    text = extract_text_from_pdf("INVOICE.pdf")
    print(text)