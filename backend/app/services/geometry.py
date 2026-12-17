from app.schemas.preparation import Dimensions, FormatRecord


def mm_to_px(value_mm: float, dpi: int) -> int:
    return round((value_mm / 25.4) * dpi)


def calculate_dimensions(width_mm: float, height_mm: float, dpi: int) -> Dimensions:
    return Dimensions(
        width_mm=width_mm,
        height_mm=height_mm,
        width_px=mm_to_px(width_mm, dpi),
        height_px=mm_to_px(height_mm, dpi),
    )


def calculate_format_geometry(format_record: FormatRecord) -> tuple[Dimensions, Dimensions, Dimensions]:
    width = format_record.width_mm
    height = format_record.height_mm or width
    safe = format_record.safe_margin_mm
    bleed = format_record.bleed_mm
    safe_area = calculate_dimensions(width - 2 * safe, height - 2 * safe, format_record.dpi)
    final_area = calculate_dimensions(width, height, format_record.dpi)
    cut_area = calculate_dimensions(width + 2 * bleed, height + 2 * bleed, format_record.dpi)
    return safe_area, final_area, cut_area
