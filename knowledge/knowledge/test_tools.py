import json
from tools import BASE_DIR, list_dir, read_file, write_file, save_note, read_notes


def _parse(res: str) -> dict:
    data = json.loads(res)
    assert isinstance(data, dict) and "ok" in data, f"Output sai chuẩn: {res}"
    return data


def run_tests():
    test_file = "logs/_test_tools_tmp.txt"
    test_path = BASE_DIR / test_file

    try:
        # 1. Test list_dir
        r1 = _parse(list_dir("."))
        assert r1["ok"] is True, f"list_dir lỗi: {r1}"
        print("[PASS] list_dir('.')")

        # 2. Test write_file (từ chối xác nhận)
        r2 = _parse(write_file(test_file, "Dòng 1", confirm_callback=lambda *_: False))
        assert r2["ok"] is False and r2["data"]["cancelled"] is True, f"write_file cancel lỗi: {r2}"
        print("[PASS] write_file (từ chối xác nhận)")

        # 3. Test write_file (đồng ý ghi mới + append)
        r3 = _parse(write_file(test_file, "Dòng 1", mode="overwrite", confirm_callback=lambda *_: True))
        assert r3["ok"] is True, f"write_file overwrite lỗi: {r3}"
        r3b = _parse(write_file(test_file, "Dòng 2", mode="append", confirm_callback=lambda *_: True))
        assert r3b["ok"] is True, f"write_file append lỗi: {r3b}"
        print("[PASS] write_file (overwrite + append)")

        # 4. Test read_file
        r4 = _parse(read_file(test_file, max_lines=10))
        assert r4["ok"] is True and "Dòng 1" in r4["data"]["content"] and "Dòng 2" in r4["data"]["content"], f"read_file lỗi: {r4}"
        print("[PASS] read_file")

        # 5. Test save_note & read_notes
        tag_test = "_test_tag"
        r5 = _parse(save_note("Ghi chú kiểm thử tự động", tag=tag_test))
        assert r5["ok"] is True, f"save_note lỗi: {r5}"
        r6 = _parse(read_notes(limit=5, tag=tag_test))
        assert r6["ok"] is True and r6["data"]["count"] >= 1, f"read_notes lỗi: {r6}"
        print("[PASS] save_note & read_notes")

        print("\nTất cả kiểm thử tools.py đều đạt!")
    finally:
        if test_path.exists():
            test_path.unlink()


if __name__ == "__main__":
    run_tests()