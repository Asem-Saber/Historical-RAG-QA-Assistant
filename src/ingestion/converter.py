from functools import lru_cache

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    PictureDescriptionApiOptions,
    TableFormerMode,
    TableStructureOptions,
)
from docling.document_converter import DocumentConverter, PdfFormatOption

from src.core.config import (
    DESCRIBE_PICTURES,
    DO_FORMULA_ENRICHMENT,
    DO_OCR,
    IMAGES_SCALE,
    LLM_API_KEY,
    LLM_BASE_URL,
    PICTURE_AREA_THRESHOLD,
    RTL_TABLE_STRUCTURE,
    TABLE_MODE,
    VISION_BATCH_SIZE,
    VISION_CONCURRENCY,
    VISION_MODEL,
    VISION_TIMEOUT,
)

DECORATIVE_MARKER = "DECORATIVE"

PICTURE_PROMPT = (
    "Describe this image so it can be found by search. Begin with what kind of "
    "visual it is, for example a chart, diagram, photograph, map, screenshot, "
    "form, floor plan, signature, seal or logo. Transcribe every piece of text "
    "it contains verbatim, including titles, labels, axis names, units, legends, "
    "row and column headings and any visible values. Then state in one or two "
    "sentences what it shows and any relationship, trend or comparison it "
    "conveys. Write plain prose with no preamble. Do not infer anything that is "
    "not legible in the image. If the image carries no information, such as a "
    "decorative rule, a background texture or a bare logo, reply with exactly "
    f"{DECORATIVE_MARKER} and nothing else."
)

TABLE_MODES = {"accurate": TableFormerMode.ACCURATE, "fast": TableFormerMode.FAST}


def build_pipeline_options(
    rtl: bool = False, describe_pictures: bool | None = None
) -> PdfPipelineOptions:
    options = PdfPipelineOptions()

    options.do_table_structure = RTL_TABLE_STRUCTURE if rtl else True
    if options.do_table_structure:
        options.table_structure_options = TableStructureOptions(
            mode=TABLE_MODES.get(TABLE_MODE, TableFormerMode.ACCURATE),
            do_cell_matching=True,
        )

    options.do_ocr = DO_OCR
    options.do_formula_enrichment = DO_FORMULA_ENRICHMENT
    options.images_scale = IMAGES_SCALE
    options.generate_page_images = False
    options.generate_picture_images = True

    describe = DESCRIBE_PICTURES if describe_pictures is None else describe_pictures
    if describe and LLM_API_KEY:
        options.enable_remote_services = True
        options.do_picture_description = True
        options.picture_description_options = PictureDescriptionApiOptions(
            url=f"{LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {LLM_API_KEY}"},
            params={"model": VISION_MODEL},
            prompt=PICTURE_PROMPT,
            timeout=VISION_TIMEOUT,
            concurrency=VISION_CONCURRENCY,
            batch_size=VISION_BATCH_SIZE,
            picture_area_threshold=PICTURE_AREA_THRESHOLD,
            provenance=VISION_MODEL,
        )

    return options


@lru_cache(maxsize=4)
def get_converter(
    rtl: bool = False, describe_pictures: bool | None = None
) -> DocumentConverter:
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(
                pipeline_options=build_pipeline_options(rtl, describe_pictures)
            )
        }
    )


def warm_converters() -> None:
    get_converter(rtl=False)
    get_converter(rtl=True)
