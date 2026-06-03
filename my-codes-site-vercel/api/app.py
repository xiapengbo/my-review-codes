"""
my-codes-site — Vercel + GitHub 版本
======================================
文件存在 GitHub 仓库里，网站跑在 Vercel 上。
"""

import os
import json
import base64
from pathlib import Path
from datetime import datetime

import requests
from flask import (
    Flask, render_template, request,
    redirect, url_for, jsonify, abort, send_file
)
from io import BytesIO

# ── 配置 ──────────────────────────────────────────────
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "")  # 格式: "用户名/仓库名"
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main")

# 中文目录名用于展示
REPO_DISPLAY_NAME = os.environ.get("REPO_DISPLAY_NAME", "复习代码")

GITHUB_API = "https://api.github.com"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "vercel-deploy-key-change-me")


# ── GitHub API 工具 ──────────────────────────────────

def gh_headers():
    return {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }


def gh_get(path):
    """GET GitHub API"""
    url = f"{GITHUB_API}/repos/{GITHUB_REPO}/{path.lstrip('/')}"
    r = requests.get(url, headers=gh_headers())
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def gh_put(path, content, message=None):
    """创建或更新文件"""
    url = f"{GITHUB_API}/repos/{GITHUB_REPO}/contents/{path.lstrip('/')}"
    data = {
        "message": message or f"上传 {path.split('/')[-1]}",
        "content": base64.b64encode(content.encode("utf-8")).decode("utf-8"),
        "branch": GITHUB_BRANCH,
    }
    # 如果文件已存在，需要提供 sha
    existing = gh_get(f"contents/{path}")
    if existing and "sha" in existing:
        data["sha"] = existing["sha"]
    r = requests.put(url, json=data, headers=gh_headers())
    if r.status_code not in (200, 201):
        raise Exception(f"GitHub API 错误: {r.status_code} {r.text}")
    return r.json()


def gh_delete(path, message=None):
    """删除文件"""
    url = f"{GITHUB_API}/repos/{GITHUB_REPO}/contents/{path.lstrip('/')}"
    existing = gh_get(f"contents/{path}")
    if not existing or "sha" not in existing:
        return None
    data = {
        "message": message or f"删除 {path.split('/')[-1]}",
        "sha": existing["sha"],
        "branch": GITHUB_BRANCH,
    }
    r = requests.delete(url, json=data, headers=gh_headers())
    if r.status_code not in (200, 204):
        raise Exception(f"GitHub API 错误: {r.status_code}")
    return True


def gh_list_dir(path=""):
    """列出目录内容"""
    data = gh_get(f"contents/{path}")
    if data is None:
        return []
    return data


def gh_get_content(path):
    """获取文件内容（文本）"""
    data = gh_get(f"contents/{path}")
    if data is None or data.get("type") != "file":
        return None, None
    content = base64.b64decode(data["content"]).decode("utf-8")
    return content, data


def gh_create_dir(path):
    """GitHub 不能建空目录，放一个 .gitkeep"""
    try:
        gh_put(f"{path}/.gitkeep", "", f"创建目录 {path}")
    except Exception:
        pass


# ── 文件类型 ──────────────────────────────────────────

ALLOWED_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx",
    ".java", ".cpp", ".c", ".h", ".hpp",
    ".go", ".rs", ".rb", ".php", ".swift",
    ".kt", ".scala", ".sql", ".sh", ".bat",
    ".ps1", ".yml", ".yaml", ".toml", ".ini",
    ".cfg", ".conf", ".json", ".xml", ".csv",
    ".md", ".txt", ".rst", ".html", ".css",
    ".scss", ".less",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
    ".pdf", ".ipynb",
}


def allowed_file(filename):
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def get_file_type(suffix):
    code = {".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".cpp", ".c", ".h", ".hpp",
            ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".scala", ".sql"}
    doc = {".md", ".txt", ".rst", ".html", ".css", ".scss", ".less"}
    img = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
    cfg = {".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".json", ".xml", ".csv"}
    if suffix in code:
        return "code"
    if suffix in doc:
        return "doc"
    if suffix in img:
        return "image"
    if suffix in cfg:
        return "config"
    if suffix == ".pdf":
        return "pdf"
    if suffix in {".sh", ".bat", ".ps1"}:
        return "script"
    if suffix == ".ipynb":
        return "notebook"
    return "other"


def format_size(size):
    if size < 1024:
        return f"{size}B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.1f}KB"
    else:
        return f"{size / 1024 / 1024:.1f}MB"


# ── 路由 ──────────────────────────────────────────────

@app.route("/")
def index():
    subdir = request.args.get("dir", "")
    try:
        items = gh_list_dir(subdir)
    except Exception:
        items = []

    files = []
    for item in items:
        name = item["name"]
        rel_path = f"{subdir}/{name}" if subdir else name
        if item["type"] == "dir":
            if name == ".gitkeep":
                continue
            files.append({
                "name": name,
                "path": rel_path,
                "type": "dir",
                "children": [],
                "count": 0,
            })
        else:
            suffix = Path(name).suffix.lower()
            files.append({
                "name": name,
                "path": rel_path,
                "type": "file",
                "file_type": get_file_type(suffix),
                "size": item.get("size", 0),
                "size_human": format_size(item.get("size", 0)),
                "modified": datetime.fromtimestamp(
                    item.get("commit", {}).get("committer", {})
                    .get("date", "").replace("T", " ")[:16]
                    or ""
                ).strftime("%Y-%m-%d %H:%M"),
                "ext": suffix,
            })

    breadcrumbs = []
    if subdir:
        parts = subdir.replace("\\", "/").split("/")
        for i, part in enumerate(parts):
            if part == ".gitkeep":
                continue
            breadcrumbs.append({"name": part, "path": "/".join(parts[: i + 1])})

    return render_template(
        "index.html",
        files=files,
        current_dir=subdir,
        breadcrumbs=breadcrumbs,
        stats={},
    )


@app.route("/upload", methods=["GET", "POST"])
def upload():
    current_dir = request.args.get("dir", "")
    message = ""
    category = ""

    if request.method == "POST":
        if "files" in request.files:
            files = request.files.getlist("files")
            count = 0
            for f in files:
                if f and f.filename:
                    filename = secure_filename(f.filename)
                    if filename and allowed_file(filename):
                        content = f.read().decode("utf-8", errors="replace")
                        gh_path = f"{current_dir}/{filename}" if current_dir else filename
                        try:
                            gh_put(gh_path, content)
                            count += 1
                        except Exception:
                            pass
            message = f"✅ 成功上传 {count} 个文件"
            category = "success"

        elif request.is_json:
            data = request.json
            filename = secure_filename(data.get("filename", ""))
            content = data.get("content", "")
            if filename and allowed_file(filename):
                gh_path = f"{current_dir}/{filename}" if current_dir else filename
                try:
                    gh_put(gh_path, content)
                    return jsonify({"status": "ok", "message": f"{filename} 已保存"})
                except Exception as e:
                    return jsonify({"status": "error", "message": str(e)}), 500
            return jsonify({"status": "error", "message": "不支持的文件类型"}), 400

    return render_template(
        "upload.html",
        message=message,
        category=category,
        current_dir=current_dir,
        allowed_exts=sorted(ALLOWED_EXTENSIONS),
        stats={},
    )


@app.route("/view/<path:filepath>")
def view_file(filepath):
    content, data = gh_get_content(filepath)
    if content is None:
        abort(404)

    name = Path(filepath).name
    suffix = Path(filepath).suffix.lower()

    from pygments import highlight
    from pygments.lexers import guess_lexer_for_filename, get_lexer_by_name
    from pygments.formatters import HtmlFormatter

    try:
        lexer = guess_lexer_for_filename(name, content)
    except Exception:
        lexer = get_lexer_by_name("text")

    formatter = HtmlFormatter(
        full=False, cssclass="codehilite",
        linenos=True, linenostart=1, style="monokai",
    )
    highlighted = highlight(content, lexer, formatter)
    css = formatter.get_style_defs(".codehilite")

    file_info = {
        "name": name,
        "path": filepath,
        "size": format_size(data.get("size", 0)),
        "lines": content.count("\n") + 1,
        "ext": suffix,
        "file_type": get_file_type(suffix),
    }

    return render_template(
        "view.html",
        file=file_info,
        content=highlighted,
        css=css,
        is_binary=False,
        stats={},
    )


@app.route("/download/<path:filepath>")
def download_file(filepath):
    content, data = gh_get_content(filepath)
    if content is None:
        abort(404)
    return send_file(
        BytesIO(content.encode("utf-8")),
        as_attachment=True,
        download_name=Path(filepath).name,
    )


@app.route("/delete/<path:filepath>", methods=["POST"])
def delete_file(filepath):
    try:
        gh_delete(filepath)
        return jsonify({"status": "ok", "message": "已删除"})
    except Exception:
        abort(500)


@app.route("/mkdir", methods=["POST"])
def mkdir():
    data = request.json
    parent = data.get("parent", "")
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"status": "error", "message": "请输入目录名"}), 400
    from werkzeug.utils import secure_filename
    name = secure_filename(name)
    gh_path = f"{parent}/{name}" if parent else name
    try:
        gh_create_dir(gh_path)
        return jsonify({"status": "ok", "message": f"目录 {name} 已创建"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/search")
def search():
    q = request.args.get("q", "").lower().strip()
    if not q or len(q) < 1:
        return jsonify([])

    # 从 GitHub 递归搜索（仅限有限深度）
    def search_dir(path=""):
        results = []
        try:
            items = gh_list_dir(path)
        except Exception:
            return results
        for item in items:
            name = item["name"]
            rel = f"{path}/{name}" if path else name
            if item["type"] == "dir" and name != ".gitkeep":
                results.extend(search_dir(rel))
            elif q in name.lower():
                suffix = Path(name).suffix.lower()
                results.append({
                    "name": name,
                    "path": rel,
                    "file_type": get_file_type(suffix),
                })
        return results

    results = search_dir()
    results.sort(key=lambda x: x["name"])
    return jsonify(results[:100])


def secure_filename(name):
    from werkzeug.utils import secure_filename as sf
    return sf(name)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
