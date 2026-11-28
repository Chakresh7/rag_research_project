from langchain_core.documents import Document
from langchain_community.document_loaders import PyMuPDFLoader


def load_pdf_pages(path: str) -> list[Document]:
    loader = PyMuPDFLoader(path)
    documents = loader.load()
    normalized: list[Document] = []
    for document in documents:
        metadata = dict(document.metadata)
        page_number = metadata.get("page")
        if page_number is None:
            page_number = metadata.get("page_number")
        if page_number is not None:
            metadata["page_number"] = int(page_number) + 1
        else:
            metadata["page_number"] = len(normalized) + 1
        normalized.append(type(document)(page_content=document.page_content, metadata=metadata))
    return normalized
