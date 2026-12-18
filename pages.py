from pypdf import PdfReader


def get_page_count(filename):

    reader = PdfReader(
        filename
    )

    return len(
        reader.pages
    )
