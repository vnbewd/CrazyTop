import json
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE_DIR = os.path.join(BASE_DIR, "knowledge")
REGISTRY_FILE = os.path.join(BASE_DIR, "tools_registry.json")
LEGACY_INDEX_FILE = os.path.join(KNOWLEDGE_DIR, "tools_doc", "tools_index.json")


def load_tools_index():
    """Đọc danh mục công cụ từ tools_registry.json (ưu tiên), fallback về tools_index.json."""
    target_path = REGISTRY_FILE if os.path.exists(REGISTRY_FILE) else LEGACY_INDEX_FILE
    if not os.path.exists(target_path):
        return {"tools": []}
    with open(target_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("tools"), list):
        data["tools"] = [t for t in data["tools"] if t.get("enabled", True)]
    return data


def load_text_knowledge(category: str, filename: str) -> str:
    path = os.path.join(KNOWLEDGE_DIR, category, filename)
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    print("=== DANH SÁCH TOOL CRAZYTOP ===")
    data = load_tools_index()
    for tool in data.get("tools", []):
        print(f"- {tool.get('intent')} -> {tool.get('script')}: {tool.get('description')}")