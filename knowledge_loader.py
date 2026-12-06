import os
import json

KNOWLEDGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge")


def load_tools_index():
    path = os.path.join(KNOWLEDGE_DIR, "tools_doc", "tools_index.json")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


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
        print(f"- {tool['intent']} -> {tool['script']}: {tool['description']}")
