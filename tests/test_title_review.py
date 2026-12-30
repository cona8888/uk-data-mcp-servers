"""The source-only check can abstain without fabricating part of a title."""

import io
import json

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_title_block import sheet

from uk_data_mcp._page_worker import copy_page
from uk_data_mcp.assurance.title_block import Word
from uk_data_mcp.title_review import cells


def read(data):
    return json.loads(copy_page(data, 1, title_only=True)[1])


def test_a_separate_issue_row_needs_two_aligned_complete_values():
    heads = [
        Word("Drawing", 860, 950, 871, 954),
        Word("Number", 873, 950, 887, 954),
        Word("Rev", 966, 949.5, 972, 953.5),
    ]
    number = Word("AB123456-XZY-STR-XX-DR-CH-00042", 860, 962.5, 944, 968)
    issue = Word("P08", 970, 962.4, 980, 968)
    assert {k: v["value"] for k, v in cells([*heads, number, issue]).items()} == {
        "drawing_id": number.text,
        "revision": issue.text,
    }
    assert not cells([*heads, issue])
    assert not cells([*heads, number])
    assert not cells([*heads, number, issue, Word("P07", 966, 959, 975, 962)])
    assert not cells([*heads, number, Word("P08", 970, 964, 980, 969)])
    assert not cells([*heads, number, Word("08", 970, 962.4, 980, 968)])


def test_a_section_name_can_contain_a_space_in_the_pdf_title():
    words = [
        Word("Drawing", 841, 918, 858, 924),
        Word("Number", 860, 918, 877, 924),
        Word("Rev", 969, 918, 979, 924),
        Word("HE123456-ABC-GEN-Section", 841, 934, 903, 942),
        Word("C-WD-C-101", 905, 934, 952, 942),
        Word("0", 970, 934, 973, 942),
    ]
    title = cells(words)
    assert title["drawing_id"] == {
        "value": "HE123456-ABC-GEN-Section C-WD-C-101",
        "bbox": [841, 934, 952, 942],
    }
    assert "drawing_id" not in cells(words[:-1])
    assert "drawing_id" not in cells([*words, Word("/", 903, 934, 905, 942)])


def revise_stream(change):
    source = PdfReader(io.BytesIO(sheet("ROAD-999")))
    page = source.pages[0]
    content = DecodedStreamObject()
    content.set_data(change(page.get_contents().get_data()))
    page[NameObject("/Contents")] = content
    out = io.BytesIO()
    with PdfWriter() as writer:
        writer.add_page(page)
        writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("mode", [b"3 Tr", b"7 Tr", b"1 1 1 rg"])
def test_suspect_layer_in_corner_withholds_both_cells(mode):
    pdf = revise_stream(lambda s: s.replace(b"BT ", b"BT " + mode + b" ", 1))
    assert read(pdf) == {"outcome": "uncertain_text", "fields": {}}


def test_rotated_source_and_multiple_competing_numbers():
    # Counter-rotate the page and content so the title is upright on screen.
    out = io.BytesIO()
    with PdfWriter() as writer:
        page = writer.add_page(PdfReader(io.BytesIO(sheet("ROAD-999"))).pages[0])
        page.rotate(90)
        page.transfer_rotation_to_content()
        page.rotate(270)
        writer.write(out)
    assert read(out.getvalue())["fields"] == read(sheet("ROAD-999"))["fields"]
    result = read(sheet("ROAD-999", extra=[(1550, 240, 11, "Drawing Number")]))
    assert not result["fields"]
    for code in ("B02", "P05"):
        result = read(sheet("ROAD-999", extra=[(1880, 106, 16, code)]))
        assert result == {"outcome": "uncertain_text", "fields": {}}
    # PDFium can eliminate an exact duplicate run. It must never double digits.
    item = read(sheet("ROAD-999", extra=[(1880, 106, 16, "C03")]))["fields"].get("revision")
    assert item is None or item["value"] == "C03"


def test_raised_revision_beside_sheet_size_requires_context():
    words = [
        Word("Drawing", 797, 950, 812, 955),
        Word("Number", 813, 950, 830, 955),
        Word("DR-880-64007", 798, 957, 946, 965),
        Word("Original", 922, 862, 933, 867),
        Word("Size", 934, 862, 940, 867),
        Word("Revision", 945, 862, 959, 867),
        Word("A1", 925, 869, 933, 875),
        Word("B08", 946, 869, 955, 875),
        Word("Scale", 923, 880, 931, 885),
    ]
    assert cells(words)["revision"]["value"] == "B08"
    assert "revision" not in cells(words[:-1])
    assert "revision" not in cells(words + [Word("Rev", 910, 813, 918, 818)])


def test_map_label_overprint_away_from_title_does_not_hide_issue():
    data = sheet("ROAD-999", extra=[(1260, 303, 14, "105"), (1260, 303, 14, "110")])
    assert read(data)["fields"]["revision"]["value"] == "C03"


def test_only_a_known_catalogue_pane_conflict_is_permitted():
    from test_bridge_crosscheck import duplicate_setting

    from uk_data_mcp.drawing_page import check_pdf_title

    title = check_pdf_title(duplicate_setting(), 1)
    assert title["check_pdf_view"] is True and "visible layers" in title["warning"]
    assert not title["fields"]
    for data in (
        duplicate_setting(conflict=True),
        duplicate_setting(nested=True),
        duplicate_setting().replace(b"/UseOC", b"/Other"),
    ):
        with pytest.raises(ValueError, match="Cannot isolate"):
            check_pdf_title(data, 1)


def test_offset_number_needs_one_intact_code_without_a_conflicting_filename():
    number = "AB2045-XP-AAA-R01_ZZ-DR-H-0725"
    words = [
        Word("Drawing", 797, 950, 812, 955),
        Word("Number", 813, 950, 830, 955),
        Word(number, 835, 954, 946, 962),
        Word("Original", 922, 862, 933, 867),
        Word("Size", 934, 862, 940, 867),
        Word("Revision", 945, 862, 959, 867),
        Word("A1", 925, 869, 933, 875),
        Word("P08", 946, 869, 955, 875),
        Word("Scale", 923, 880, 931, 885),
    ]
    assert {k: v["value"] for k, v in cells(words).items()} == {
        "drawing_id": number,
        "revision": "P08",
    }
    for extra in (
        Word("00", 947, 954, 952, 962),
        Word("ABC", 823, 957, 832, 963),
        Word(number[:-1] + "6.dwg", 840, 964, 958, 968),
        Word("Drawing Number", 813, 914, 840, 919),
    ):
        assert not cells([*words, extra])
    for bad in (number + ".dwg", "TRL1000/APP/2.22", "42.0", "2026-12-31"):
        assert not cells([*words[:2], Word(bad, 835, 954, 946, 962), *words[3:]])


def test_raised_sheet_size_status_and_issue_stay_in_separate_columns():
    code = "AB2025-XP-AAA-R01_ZZ-DR-H-0715"
    words = [
        Word("Drawing", 800, 950, 816, 955),
        Word("Number", 817, 950, 834, 955),
        Word(code, 807, 959, 948, 969),
        Word("Sheet", 800, 924, 818, 929),
        Word("Size", 819, 924, 830, 929),
        Word("Scale", 842, 924, 858, 929),
        Word("Status", 890, 924, 907, 929),
        Word("REVISION", 943, 924, 960, 929),
        Word("A1", 809, 932, 818, 942),
        Word("S2", 894, 932, 903, 942),
        Word("P01", 948, 932, 961, 942),
    ]
    result = cells(words)
    assert result["drawing_id"]["value"] == code
    assert result["revision"]["value"] == "P01"
    assert "revision" not in cells(words[:6] + words[7:])
    assert "revision" not in cells(words[:-1])
    assert "revision" not in cells(words + [Word("R02", 943, 940, 961, 947)])
    assert "revision" not in cells(words + [Word("Rev", 951, 757, 963, 762)])


def test_client_number_is_corroboration_only_for_a_neighbouring_issue():
    words = [
        Word("Drawing", 785, 920, 799, 925),
        Word("Number", 800, 920, 815, 925),
        Word("AB3215-AB-BB-G01_SK-DR-X-0004", 823, 925, 935, 933),
        Word("Client", 785, 910, 795, 915),
        Word("No.", 796, 910, 802, 915),
        Word("AB3215", 811, 910, 835, 915),
        Word("Rev", 940, 905, 948, 916),
        Word("P02", 955, 907, 969, 914),
    ]
    assert cells(words)["revision"]["value"] == "P02"
    words[5] = Word("AB3216", 811, 910, 835, 915)
    assert "revision" not in cells(words)
    assert not cells(words[:2] + words[3:])


def test_revision_digit_beside_a_shared_number_is_not_a_sheet_identifier():
    words = [
        Word("Drawing", 830, 915, 841, 919),
        Word("Number", 842, 915, 853, 919),
        Word("TR32222/APP/2.3", 861, 934, 915, 943),
        Word("Rev:", 946, 915, 952, 919),
        Word("0", 957, 934, 961, 943),
    ]
    assert cells(words) == {"revision": {"value": "0", "bbox": [957, 934, 961, 943]}}
    assert not cells(words + [Word("1", 962, 934, 966, 943)])
    assert not cells(words[:2] + words[3:])


def test_pair_from_components_requires_a_full_grid_and_distinct_issue():
    words = [
        Word("Drawing", 800, 892, 813, 897),
        Word("Number", 814, 892, 827, 897),
        Word("Rev", 947, 892, 957, 897),
        Word("P04", 950, 911, 965, 919),
    ]
    for xs, heads, values, y, dy in [
        ([800, 850, 890], "Scheme Originator Volume", "TX21 TST FL", 900, 9),
        ([800, 852, 870, 890], "Location Type Role Number", "AL_04 DR S 0002", 930, -9),
    ]:
        for x, h, v in zip(xs, heads.split(), values.split(), strict=True):
            words.extend((Word(h, x, y, x + 10, y + 5), Word(v, x, y + dy, x + 12, y + dy + 8)))
    fields = cells(words)
    assert fields["drawing_id"]["value"] == "TX21-TST-FL-AL_04-DR-S-0002"
    assert fields["drawing_id"]["source"] == "component_cells"
    assert fields["revision"]["value"] == "P04"
    assert not cells(words[:-1])
    assert not cells(words + [Word("P02", 949, 921, 966, 928)])


def highways_grid(*, project=False):
    words = [Word("Drawing", 800, 892, 813, 897), Word("Number", 814, 892, 827, 897)]
    if project:
        words.extend(
            [
                Word("Project", 944, 892, 956, 897),
                Word("Ref", 957, 892, 964, 897),
                Word("No.", 965, 892, 971, 897),
                Word("HE123456", 944, 900, 969, 907),
                Word("Revision", 944, 911, 965, 916),
                Word("P04", 948, 920, 958, 927),
            ]
        )
    else:
        words.extend([Word("Rev", 947, 892, 957, 897), Word("P04", 950, 912, 965, 919)])
    for x, h in zip([800, 812, 850, 890], ["HE", "PIN", "Originator", "Volume"], strict=True):
        words.append(Word(h, x, 900, x + 10, 905))
    for x, h in zip([800, 852, 870, 890], ["Location", "Type", "Role", "Number"], strict=True):
        words.append(Word(h, x, 935, x + 10, 940))
    for y, xs, values in [
        (908, [800, 850, 890], ["HE123456", "ABC", "HGN"]),
        (920, [800, 852, 870, 890], ["BZ_04", "DR", "CH", "0031"]),
    ]:
        for x, v in zip(xs, values, strict=True):
            words.append(Word(v, x, y, x + 12, y + 8))
    return words


@pytest.mark.parametrize("project", [True, False])
def test_seven_part_grid_checks_each_heading_and_the_complete_issue(project):
    words = highways_grid(project=project)
    fields = cells(words)
    assert fields["drawing_id"] == {
        "value": "HE123456-ABC-HGN-BZ_04-DR-CH-0031",
        "bbox": [800, 908, 902, 928],
        "source": "component_cells",
    }
    assert fields["revision"]["value"] == "P04"
    for extra in [
        Word("P07", 950, 930, 965, 937),
        Word("Rev", 913, 900, 921, 905),
        Word("CH", 871, 920, 883, 928),
        Word("DrawingNo", 820, 831, 846, 836),
    ]:
        assert "drawing_id" not in cells([*words, extra])
    assert "drawing_id" not in cells(words[:-1])
    if project:
        words[5] = Word("HE123459", 944, 900, 969, 907)
        assert "drawing_id" not in cells(words)


@pytest.mark.parametrize(
    "old,new,shift",
    [
        ("PIN", "Plan", 0),
        ("Volume", "Phase", 0),
        ("HGN", "HGN", 12),
        ("DR", "SK", 0),
        ("0031", "031", 0),
        ("0031", "0031 ", 0),
        ("P04", "P4", 0),
        ("P04", "P04", 15),
    ],
)
def test_grid_withholds_partly_aligned_or_ambiguous_number(old, new, shift):
    words = [
        Word(new, w.left + shift, w.top, w.right + shift, w.bottom) if w.text == old else w
        for w in highways_grid()
    ]
    assert "drawing_id" not in cells(words)


def test_second_number_requires_a_distinct_application_caption_and_set_reference():
    words = highways_grid() + [
        Word("Development", 808, 814, 827, 819),
        Word("Consent", 829, 814, 841, 819),
        Word("Order", 842, 814, 851, 819),
        Word("Drawing", 853, 814, 868, 819),
        Word("Number", 869, 814, 883, 819),
    ]
    assert not cells(words)
    assert not cells(words + [Word("HE123456", 810, 823, 855, 831)])
    words.append(Word("TR012345/APP/2.1", 810, 823, 855, 831))
    assert cells(words)["drawing_id"]["value"] == "HE123456-ABC-HGN-BZ_04-DR-CH-0031"
    assert not cells(words + [Word("P04", 880, 823, 895, 831)])
    assert not cells([w for w in words if w.text != "Order"])


def test_survey_points_and_shared_caption_glyphs_never_erase_decimal_or_issue_conflicts():
    from uk_data_mcp.title_review import _away_from_title, _caption_ligature

    caption = Word("DRAWINGNUMBER", 806, 947, 846, 959)
    left = Word("R", 811, 947, 816, 959)
    right = Word("A", 811, 947, 816, 959)
    fields = {"drawing_id": {"value": "TX-1212", "bbox": [809, 960, 864, 971]}}
    assert _away_from_title([caption], [(732, 829)])
    assert not _away_from_title([caption], [(732, 829), (820, 964)])
    assert not _away_from_title([], [(732, 829)])
    assert _caption_ligature(left, right, [caption], fields)
    assert not _caption_ligature(left, left, [caption], fields)
    assert not _caption_ligature(right, left, [caption], fields)
    fields["drawing_id"]["bbox"][1] = 954
    assert not _caption_ligature(left, right, [caption], fields)


def test_shared_document_and_numbered_sheet_are_required_for_a_footer():
    from test_archive_marks import LABEL, VALUE

    def pdf(*, number=VALUE, count="2 of 4", panel="TR98765/APP/2.3"):
        # Use the fixture's ordinary sheet font with the scale and issue
        # on the same baseline, in the row below the large set reference.
        def draw(_):
            return "\n".join(
                f"BT /F1 {size} Tf {x} {y} Td <{s.encode('ascii').hex()}> Tj ET"
                for x, y, size, s in (
                    (1660, 112, 6, "Drawing Number"),
                    (1680, 77, 20, panel),
                    (1710, 45, 6, "Scale:"),
                    (1800, 45, 6, "Sheet:"),
                    (1827, 45, 7, count),
                    (1866, 45, 6, "Rev:"),
                    (1884, 43, 12, "C01"),
                    (100, 32, 14, LABEL),
                    (445, 32, 14, number),
                )
            ).encode("ascii")

        return revise_stream(draw)

    result = read(pdf())["fields"]
    assert result["drawing_id"]["value"] == VALUE
    assert result["drawing_id"]["source"] == "projectwise_footer"
    assert result["drawing_id"]["bbox"][0] < 600
    assert result["revision"]["value"] == "C01"
    assert "drawing_id" not in read(pdf(number=""))["fields"]
    assert "drawing_id" not in read(pdf(number=VALUE + ".dwg"))["fields"]
    assert "drawing_id" not in read(pdf(count="4 of 2"))["fields"]
    assert "drawing_id" not in read(pdf(panel=""))["fields"]


def test_title_path_opens_a_dense_page_once(monkeypatch):
    import pypdfium2 as pdfium

    loads = []
    open_page = pdfium.PdfDocument.__getitem__

    def counted(doc, index):
        loads.append(index)
        return open_page(doc, index)

    monkeypatch.setattr(pdfium.PdfDocument, "__getitem__", counted)
    assert read(sheet("ROAD-123"))["fields"]["drawing_id"]["value"] == "ROAD-123"
    assert loads == [0]


def test_do_not_report_an_application_or_a_filename_as_a_drawing():
    for number in ("TR123456/APP/2.9", "ABC-123.dwg"):
        assert "drawing_id" not in read(sheet(number))["fields"]
    words = [
        Word("Application", 815, 944, 833, 949),
        Word("Document", 834, 944, 849, 949),
        Word("Number", 850, 944, 862, 949),
        Word("Rev", 914, 944, 920, 949),
        Word("TR019999", 827, 953, 863, 966),
        Word("D06", 915, 953, 926, 966),
    ]
    assert cells(words) == {"revision": {"value": "D06", "bbox": [915, 953, 926, 966]}}
    assert not cells(words[1:])
    assert not cells(words + [Word("P", 909, 953, 914, 966)])
