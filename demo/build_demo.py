"""Đóng gói web thành trang tĩnh (không cần backend) để đưa lên GitHub Pages.

    python demo/build_demo.py --api http://127.0.0.1:8000/api/v1 --work <thư mục tạm>

Cần: backend đang chạy và có dữ liệu, Node.js >= 20. Kết quả nằm ở <thư mục tạm>/out -> đẩy lên nhánh gh-pages.
Mã nguồn frontend/ không bị thay đổi: script sửa trên bản sao trong thư mục tạm.
"""

import argparse
import json
import re
import shutil
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ADAPTER = '''
import { AxiosError, type AxiosAdapter, type AxiosResponse } from "axios";

const BASE = "__BASE__/demo-api";
const plain = (s: string) => s.normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").replace(/đ/gi, "d").toLowerCase();
const load = async (name: string) => {
  const res = await fetch(`${BASE}/${name}.json`);
  return res.ok ? res.json() : null;
};

/** Bản demo tĩnh: đọc JSON đã xuất sẵn thay cho gọi backend. */
export const demoAdapter: AxiosAdapter = async (config) => {
  const url = config.url ?? "";
  const p = (config.params ?? {}) as Record<string, string | number>;
  const reply = (status: number, data: unknown): AxiosResponse => ({ status, statusText: "", data, headers: {}, config });
  const fail = (status: number, detail: unknown) => {
    throw new AxiosError("demo", undefined, config, null, reply(status, { detail }));
  };
  if ((config.method ?? "get").toLowerCase() !== "get") {
    fail(400, "Bản demo online chỉ để xem. Hãy chạy dự án trên máy để dùng chức năng này.");
  }
  if (url === "/stocks/search") {
    const words = plain(String(p.q ?? "")).split(/\\s+/).filter(Boolean);
    const all = (await load("search")) as { ticker: string }[];
    const text = (s: unknown) => plain(Object.values(s as object).join(" "));
    const hits = all.filter((s) => words.every((w) => text(s).includes(w)));
    hits.sort((a, b) => Number(plain(b.ticker).startsWith(words[0])) - Number(plain(a.ticker).startsWith(words[0])));
    return reply(200, { success: true, message: "OK", data: hits.slice(0, Number(p.limit ?? 8)) });
  }
  if (url === "/stocks/quotes") {
    const all = (await load("quotes")) as { ticker: string }[];
    const want = p.tickers ? String(p.tickers).split(",") : null;
    const data = want ? want.flatMap((t) => all.filter((q) => q.ticker === t)) : all;
    return reply(200, { success: true, message: "OK", data });
  }
  if (url === "/stocks/screener") return reply(200, { success: true, message: "OK", data: await load("screener") });
  const m = url.match(/^\\/stocks\\/([^/]+)\\/(dashboard|history|financials|insights|documents)$/);
  const data = m && (await load(`${m[1].toUpperCase()}/${m[2]}${m[2] === "financials" ? `-${p.period}` : ""}`));
  if (!data) fail(404, { code: "STOCK_NOT_FOUND", message: "Bản demo online chỉ có dữ liệu các mã VN30" });
  return reply(200, { success: true, message: "OK", data });
};
'''


def patch(path: Path, pairs: list[tuple[str, str]]) -> None:
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if text.count(old) != 1:
            raise SystemExit(f"{path}: không tìm thấy đúng một chỗ cần sửa: {old!r}")
        text = text.replace(old, new)
    path.write_bytes(text.encode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--base", default="/BT_GIUA_KY", help="đường dẫn gốc trên GitHub Pages (= /tên-repo)")
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    app = args.work / "app"
    shutil.copytree(ROOT / "frontend", app, dirs_exist_ok=True, ignore=shutil.ignore_patterns("node_modules", ".next", ".env*"))

    def get(path: str):
        with urllib.request.urlopen(args.api + path, timeout=60) as res:
            return json.load(res)["data"]

    # 1. Xuất dữ liệu
    data_dir = app / "public" / "demo-api"
    screener = get("/stocks/screener?group=VN30")
    tickers = sorted(i["ticker"] for i in screener)

    def save(name: str, data) -> None:
        path = data_dir / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    save("screener", screener)
    save("quotes", get("/stocks/quotes?tickers=" + ",".join(tickers)))
    save("search", [next(s for s in get(f"/stocks/search?q={t}&limit=8") if s["ticker"] == t) for t in tickers])
    jobs = [(t, n, q) for t in tickers for n, q in (
        ("dashboard", "dashboard"), ("history", "history?limit=2000&indicators=true"), ("insights", "insights?days=90"),
        ("documents", "documents"), ("financials-year", "financials?period=year"), ("financials-quarter", "financials?period=quarter"))]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda j: save(f"{j[0]}/{j[1]}", get(f"/stocks/{j[0]}/{j[2]}")), jobs))
    as_of = json.loads((data_dir / tickers[0] / "dashboard.json").read_text(encoding="utf-8"))["technical"]["as_of"]
    as_of = "/".join(reversed(as_of.split("-")))
    print(f"Đã xuất {len(tickers)} mã, giá tới {as_of}")

    # 2. Sửa bản sao: đọc JSON tĩnh, xuất HTML tĩnh, thêm đường dẫn gốc
    (app / "src/lib/demo.ts").write_text(ADAPTER.replace("__BASE__", args.base).lstrip(), encoding="utf-8")
    patch(app / "src/lib/api.ts", [
        ('import type { components } from "./api-types";', 'import type { components } from "./api-types";\nimport { demoAdapter } from "./demo";'),
        ("  timeout: 15_000,\n", "  timeout: 15_000,\n  adapter: demoAdapter,\n")])
    patch(app / "next.config.ts", [
        ('  output: "standalone",\n', f'  output: "export",\n  basePath: "{args.base}",\n  trailingSlash: true,\n  images: {{ unoptimized: true }},\n'),
        ("  cacheComponents: true,\n", ""), ("  partialPrefetching: true,\n", "")])
    patch(app / "src/app/stocks/[ticker]/page.tsx", [("export async function generateMetadata",
        f"export const dynamicParams = false;\nexport function generateStaticParams() {{\n  return {json.dumps(tickers)}.map((ticker) => ({{ ticker }}));\n}}\n\nexport async function generateMetadata")])
    patch(app / "src/components/layout/AppShell.tsx", [("Đơn vị đồng", f"Đơn vị đồng · Bản demo, số liệu tới {as_of}")])
    for file in (app / "src").rglob("*.tsx"):
        text = file.read_bytes().decode("utf-8")
        new = re.sub(r'src="/(images|covers)/', rf'src="{args.base}/\1/', text)
        if new != text:
            file.write_bytes(new.encode("utf-8"))

    # 3. Build
    for cmd in ("npm ci --no-audit --no-fund", "npm run build"):
        subprocess.run(cmd, cwd=app, shell=True, check=True)
    out = args.work / "out"
    shutil.copytree(app / "out", out, dirs_exist_ok=True)
    (out / ".nojekyll").touch()  # GitHub Pages bỏ qua thư mục _next nếu thiếu file này
    print("Xong:", out)


if __name__ == "__main__":
    main()
