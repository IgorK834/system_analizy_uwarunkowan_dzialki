import { readFileSync } from "node:fs";
import path from "node:path";
import { deflateRawSync } from "node:zlib";

import { describe, expect, it } from "vitest";

import {
  AuditArchiveError,
  MAX_ENTRIES,
  MAX_FILE_BYTES,
  compareCodePoints,
  inflateRaw,
  listZipEntries,
  pyRepr,
  readFileBytes,
  sha256Hex,
  verifyAuditArchive,
} from "./verifyAudit";

const FIXTURES = path.resolve(__dirname, "../test/fixtures/audit-packages");

type CliCase = {
  id: string;
  file: string;
  description: string;
  package_sha256: string | null;
  archive_sha256: string;
  cli: { exit_code: number; problems: string[] };
};

const cases = JSON.parse(readFileSync(path.join(FIXTURES, "expected.json"), "utf8")) as CliCase[];
const load = (name: string) => new Uint8Array(readFileSync(path.join(FIXTURES, name)));

type RawEntry = { name: string; data: Uint8Array | string; method?: 0 | 8; declaredSize?: number; flags?: number };

/** Minimalny zapis ZIP do testów (CRC pomijany — czytnik go nie sprawdza, bo o zgodności decyduje SHA-256). */
function makeZip(entries: RawEntry[], eocd: { count?: number; disk?: number; comment?: number } = {}): Uint8Array {
  const parts: Buffer[] = [];
  const central: Buffer[] = [];
  let offset = 0;
  for (const entry of entries) {
    const data = Buffer.from(typeof entry.data === "string" ? entry.data : entry.data);
    const method = entry.method ?? 8;
    const payload = method === 8 ? deflateRawSync(data) : data;
    const name = Buffer.from(entry.name, "utf8");
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(method, 8);
    local.writeUInt32LE(payload.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    parts.push(local, name, payload);
    const head = Buffer.alloc(46);
    head.writeUInt32LE(0x02014b50, 0);
    head.writeUInt16LE(entry.flags ?? 0x800, 8);
    head.writeUInt16LE(method, 10);
    head.writeUInt32LE(payload.length, 20);
    head.writeUInt32LE(entry.declaredSize ?? data.length, 24);
    head.writeUInt16LE(name.length, 28);
    head.writeUInt32LE(offset, 42);
    central.push(head, name);
    offset += local.length + name.length + payload.length;
  }
  const directory = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(eocd.disk ?? 0, 4);
  end.writeUInt16LE(eocd.count ?? entries.length, 8);
  end.writeUInt16LE(eocd.count ?? entries.length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return new Uint8Array(Buffer.concat([...parts, directory, end]));
}

async function manifestFor(files: Record<string, string>, extra: Record<string, unknown> = {}): Promise<string> {
  const list = [];
  for (const [name, data] of Object.entries(files)) {
    list.push({ name, bytes: Buffer.byteLength(data), sha256: await sha256Hex(new TextEncoder().encode(data)) });
  }
  return JSON.stringify({ schema_version: "audit-package/1", files: list, ...extra });
}

async function goodPackage(): Promise<{ files: Record<string, string>; zip: (extra?: RawEntry[]) => Promise<Uint8Array> }> {
  const files = { "analysis.json": '{"a":1}', "README.md": "# Opis", "layers/x.geojson": "{}" };
  const manifest = await manifestFor(files);
  return {
    files,
    zip: async (extra = []) =>
      makeZip([
        ...Object.entries(files).map(([name, data]) => ({ name, data })),
        { name: "manifest.json", data: manifest },
        ...extra,
      ]),
  };
}

describe("porównanie z weryfikatorem CLI (10 paczek z prawdziwego eksportera)", () => {
  it("ma 10 paczek, w tym zgodne i zmodyfikowane", () => {
    expect(cases).toHaveLength(10);
    expect(cases.filter((item) => item.cli.exit_code === 0).length).toBeGreaterThanOrEqual(2);
    expect(cases.filter((item) => item.cli.exit_code === 1).length).toBeGreaterThanOrEqual(7);
  });

  for (const item of cases) {
    it(`${item.id}: ${item.description}`, async () => {
      const archive = load(item.file);
      expect(await sha256Hex(archive)).toBe(item.archive_sha256);
      const result = await verifyAuditArchive(archive, { expectedPackageSha256: item.package_sha256 });
      expect(result.state === "ok" ? 0 : 1).toBe(item.cli.exit_code);
      // Te same komunikaty, w tej samej kolejności co CLI.
      expect(result.problems.map((problem) => problem.message)).toEqual(item.cli.problems);
      expect(result.packageHashChecked).toBe(item.package_sha256 !== null);
    });
  }

  it("zmiana jednego bajtu w którymkolwiek pliku wskazuje dokładnie ten plik", async () => {
    const valid = load("01-multizone-ok.zip");
    const entries = listZipEntries(valid).filter((entry) => !entry.isDirectory);
    const raw = new Map<string, Uint8Array>();
    for (const entry of entries) {
      const dv = new DataView(valid.buffer, valid.byteOffset, valid.byteLength);
      const start = entry.localOffset + 30 + dv.getUint16(entry.localOffset + 26, true) + dv.getUint16(entry.localOffset + 28, true);
      raw.set(entry.name, await inflateRaw(valid.subarray(start, start + entry.compressedSize), entry.size));
    }
    const names = [...raw.keys()].filter((name) => name !== "manifest.json");
    expect(names.length).toBeGreaterThan(5);
    for (const name of names) {
      const tampered = new Uint8Array(raw.get(name)!);
      tampered[Math.floor(tampered.length / 2)] ^= 0x01;
      const zip = makeZip([...raw.entries()].map(([entryName, data]) => ({ name: entryName, data: entryName === name ? tampered : data })));
      const result = await verifyAuditArchive(zip);
      expect(result.problems.map((problem) => problem.file)).toEqual([name]);
      expect(result.problems[0]).toMatchObject({ code: "bad_hash", message: `zła suma SHA-256: ${name}` });
    }
  });
});

describe("semantyka weryfikacji", () => {
  it("zgodna paczka, z sumą całej paczki i bez niej", async () => {
    const { zip } = await goodPackage();
    const archive = await zip();
    const plain = await verifyAuditArchive(archive);
    expect(plain).toMatchObject({ state: "ok", problems: [], fileCount: 4, packageHashChecked: false });
    const signed = await verifyAuditArchive(archive, { expectedPackageSha256: ` ${plain.packageSha256.toUpperCase()} ` });
    expect(signed).toMatchObject({ state: "ok", packageHashChecked: true });
  });

  it("zła suma całej paczki jest problemem bez nazwy pliku", async () => {
    const { zip } = await goodPackage();
    const result = await verifyAuditArchive(await zip(), { expectedPackageSha256: "ab" });
    expect(result.problems).toHaveLength(1);
    expect(result.problems[0]).toMatchObject({ code: "package_hash", file: null });
  });

  it("brak pliku, plik spoza manifestu, zły rozmiar i zła suma", async () => {
    const files = { "a.txt": "aaa", "b.txt": "bbb", "c.txt": "ccc" };
    const manifest = await manifestFor(files);
    const archive = makeZip([
      { name: "manifest.json", data: manifest },
      { name: "a.txt", data: "aaaa" },
      { name: "c.txt", data: "ccd" },
      { name: "extra.txt", data: "x" },
      { name: "folder/", data: "" },
    ]);
    const result = await verifyAuditArchive(archive);
    expect(result.problems.map((problem) => [problem.code, problem.file])).toEqual([
      ["bad_size", "a.txt"],
      ["bad_hash", "a.txt"],
      ["missing_file", "b.txt"],
      ["bad_hash", "c.txt"],
      ["extra_file", "extra.txt"],
    ]);
    expect(result.fileCount).toBe(4);
  });

  it("obsługuje metodę stored", async () => {
    const files = { "a.txt": "aaa" };
    const archive = makeZip([
      { name: "a.txt", data: "aaa", method: 0 },
      { name: "manifest.json", data: await manifestFor(files), method: 0 },
    ]);
    expect((await verifyAuditArchive(archive)).state).toBe("ok");
  });

  it("brak manifestu, nieczytelny manifest, zły schemat i niepoprawne wpisy", async () => {
    expect((await verifyAuditArchive(makeZip([{ name: "a.txt", data: "a" }]))).problems.map((p) => p.message)).toEqual([
      "brak manifest.json",
    ]);
    const unreadable = await verifyAuditArchive(makeZip([{ name: "manifest.json", data: "{nie json" }]));
    expect(unreadable.problems[0]).toMatchObject({ code: "manifest_unreadable" });
    expect(unreadable.problems[0].message).toMatch(/^manifest nieczytelny: /);
    const notUtf8 = await verifyAuditArchive(makeZip([{ name: "manifest.json", data: new Uint8Array([0xff, 0xfe, 0x7b]) }]));
    expect(notUtf8.problems[0].code).toBe("manifest_unreadable");
    const array = await verifyAuditArchive(makeZip([{ name: "manifest.json", data: "[]" }]));
    expect(array.problems[0].code).toBe("manifest_invalid");
    const schema = await verifyAuditArchive(makeZip([{ name: "manifest.json", data: '{"schema_version":"audit-package/2","files":[]}' }]));
    expect(schema.problems.map((p) => p.message)).toEqual(["nieobsługiwany schemat manifestu: 'audit-package/2'"]);
    const noSchema = await verifyAuditArchive(makeZip([{ name: "manifest.json", data: "{}" }]));
    expect(noSchema.problems.map((p) => p.message)).toEqual(["nieobsługiwany schemat manifestu: None"]);
    const badFiles = await verifyAuditArchive(
      makeZip([{ name: "manifest.json", data: '{"schema_version":"audit-package/1","files":{"a":1}}' }]),
    );
    expect(badFiles.problems.map((p) => p.code)).toEqual(["manifest_invalid"]);
    const badEntries = await verifyAuditArchive(
      makeZip([{ name: "manifest.json", data: '{"schema_version":"audit-package/1","files":[null,{"name":"a","bytes":"1","sha256":"x"}]}' }]),
    );
    expect(badEntries.problems.map((p) => p.message)).toEqual([
      "manifest nieczytelny: nieprawidłowy wpis files[0]",
      "manifest nieczytelny: nieprawidłowy wpis files[1]",
    ]);
  });

  it("niebezpieczne nazwy i zduplikowane wpisy", async () => {
    const { zip } = await goodPackage();
    const archive = await zip([
      { name: "../ucieczka.txt", data: "x" },
      { name: "/abs.txt", data: "x" },
      { name: "ząb.txt", data: "x" },
      { name: "analysis.json", data: '{"a":1}' },
    ]);
    const result = await verifyAuditArchive(archive);
    const codes = result.problems.map((problem) => problem.code);
    expect(codes.filter((code) => code === "unsafe_name")).toHaveLength(3);
    expect(codes).toContain("duplicate_entry");
    expect(result.problems.find((problem) => problem.file === "ząb.txt")?.message).toBe("niebezpieczna nazwa wpisu: 'ząb.txt'");
  });

  it("rozpakowuje tylko pliki z manifestu (plik spoza manifestu może być uszkodzony)", async () => {
    const files = { "a.txt": "aaa" };
    const archive = makeZip([
      { name: "a.txt", data: "aaa" },
      { name: "manifest.json", data: await manifestFor(files) },
      { name: "bomba.bin", data: "x", declaredSize: 5 },
    ]);
    const result = await verifyAuditArchive(archive);
    expect(result.problems.map((problem) => problem.code)).toEqual(["extra_file"]);
  });
});

describe("limity i odporność na uszkodzone archiwa", () => {
  const reject = async (archive: Uint8Array, pattern: RegExp) => {
    await expect(verifyAuditArchive(archive)).rejects.toThrow(AuditArchiveError);
    await expect(verifyAuditArchive(archive)).rejects.toThrow(pattern);
  };

  it("odrzuca nie-ZIP i puste dane", async () => {
    await reject(new TextEncoder().encode("to nie jest zip"), /To nie jest archiwum ZIP/);
    await reject(new Uint8Array(0), /To nie jest archiwum ZIP/);
  });

  it("odrzuca zbyt dużo wpisów, zbyt duży plik i zbyt dużą sumę", async () => {
    const many = Array.from({ length: MAX_ENTRIES + 1 }, (_, index) => ({ name: `f${index}.txt`, data: "", method: 0 as const }));
    await reject(makeZip(many), /limit/);
    await reject(makeZip([{ name: "duzy.bin", data: "x", method: 0, declaredSize: MAX_FILE_BYTES + 1 }]), /przekracza limit/);
    const halves = [0, 1, 2].map((index) => ({ name: `p${index}.bin`, data: "x", method: 0 as const, declaredSize: MAX_FILE_BYTES }));
    await reject(makeZip(halves), /Suma rozmiarów/);
  });

  it("odrzuca bombę ZIP (rozpakowane dane większe niż zadeklarowane)", async () => {
    const bomb = makeZip([
      { name: "manifest.json", data: Buffer.alloc(200_000, 0x20), declaredSize: 100 },
    ]);
    await reject(bomb, /bomby ZIP|nie zgadza się/);
  });

  it("odrzuca rozmiar niezgodny z centralnym katalogiem i uszkodzone dane deflate", async () => {
    await reject(makeZip([{ name: "manifest.json", data: "{}", method: 0, declaredSize: 5 }]), /nie zgadza się/);
    const broken = makeZip([{ name: "manifest.json", data: "{}", method: 0 }]);
    const dv = new DataView(broken.buffer, broken.byteOffset);
    dv.setUint16(10, 8, true); // central: metoda deflate dla danych stored
    const central = broken.findIndex((_, index) => index > 10 && dv.getUint32(index, true) === 0x02014b50);
    dv.setUint16(central + 10, 8, true);
    await reject(broken, /Nie można rozpakować/);
  });

  it("odrzuca ZIP64, szyfrowanie, nieznaną metodę, wielodyskowość i uszkodzony katalog", async () => {
    await reject(makeZip([{ name: "a", data: "x" }], { count: 0xffff }), /ZIP64/);
    await reject(makeZip([{ name: "a", data: "x", flags: 0x801 }]), /Szyfrowane/);
    const method = makeZip([{ name: "a", data: "x", method: 0 }]);
    const dv = new DataView(method.buffer, method.byteOffset);
    const at = method.findIndex((_, index) => dv.getUint32(index, true) === 0x02014b50);
    dv.setUint16(at + 10, 12, true);
    await reject(method, /Nieobsługiwana metoda/);
    await reject(makeZip([{ name: "a", data: "x" }], { disk: 1 }), /wielodyskowe/);
    const damaged = makeZip([{ name: "a", data: "x" }]);
    const ddv = new DataView(damaged.buffer, damaged.byteOffset);
    const centralAt = damaged.findIndex((_, index) => ddv.getUint32(index, true) === 0x02014b50);
    damaged[centralAt] = 0;
    await reject(damaged, /Uszkodzony centralny katalog/);
    const zip64Size = makeZip([{ name: "a", data: "x" }]);
    const zdv = new DataView(zip64Size.buffer, zip64Size.byteOffset);
    const zAt = zip64Size.findIndex((_, index) => zdv.getUint32(index, true) === 0x02014b50);
    zdv.setUint32(zAt + 20, 0xffffffff, true);
    await reject(zip64Size, /ZIP64/);
  });

  it("odrzuca uszkodzony nagłówek lokalny i wpis poza plikiem", async () => {
    const { zip } = await goodPackage();
    const archive = await zip();
    const entries = listZipEntries(archive);
    const local = new Uint8Array(archive);
    local[entries[0].localOffset] = 0;
    await reject(local, /Uszkodzony nagłówek wpisu/);
    const dv = new DataView(archive.buffer.slice(0) as ArrayBuffer);
    const copy = new Uint8Array(dv.buffer);
    const first = copy.findIndex((_, index) => dv.getUint32(index, true) === 0x02014b50);
    dv.setUint32(first + 20, 0x7fffffff, true);
    await reject(copy, /poza plik/);
  });

  it("zgłasza brak Web Crypto i DecompressionStream", async () => {
    const original = Object.getOwnPropertyDescriptor(globalThis, "crypto");
    Object.defineProperty(globalThis, "crypto", { configurable: true, value: {} });
    try {
      await expect(sha256Hex(new Uint8Array(1))).rejects.toThrow(/Web Crypto/);
    } finally {
      Object.defineProperty(globalThis, "crypto", original!);
    }
    const stream = globalThis.DecompressionStream;
    // @ts-expect-error symulacja starej przeglądarki
    globalThis.DecompressionStream = undefined;
    try {
      await expect(inflateRaw(new Uint8Array(1), 1)).rejects.toThrow(/DecompressionStream/);
    } finally {
      globalThis.DecompressionStream = stream;
    }
  });

  it("używa wstrzykniętego dekompresora i odrzuca zbyt duży plik wejściowy", async () => {
    const { zip } = await goodPackage();
    const archive = await zip();
    const calls: number[] = [];
    const result = await verifyAuditArchive(archive, {
      inflate: async (data, max) => {
        calls.push(max);
        return new Uint8Array(await inflateRaw(data, max));
      },
    });
    expect(calls.length).toBe(4);
    expect(result.state).toBe("ok");
    await expect(verifyAuditArchive(archive, { inflate: async () => new Uint8Array(0) })).rejects.toThrow(/nie zgadza się/);
    await expect(readFileBytes({ size: 70 * 1024 * 1024 } as Blob)).rejects.toThrow(/zbyt duży/);
    expect(await readFileBytes(new Blob([new Uint8Array([1, 2])]))).toEqual(new Uint8Array([1, 2]));
  });
});

describe("formatowanie zgodne z CLI", () => {
  it("pyRepr odwzorowuje repr Pythona", () => {
    expect(pyRepr("a")).toBe("'a'");
    expect(pyRepr("it's")).toBe('"it\'s"');
    expect(pyRepr("a'b\"c")).toBe("'a\\'b\"c'");
    expect(pyRepr("a\\b\n\r\t\u0001\u007f")).toBe("'a\\\\b\\n\\r\\t\\x01\\x7f'");
    expect(pyRepr(null)).toBe("None");
    expect(pyRepr(undefined)).toBe("None");
    expect(pyRepr(true)).toBe("True");
    expect(pyRepr(false)).toBe("False");
    expect(pyRepr(3)).toBe("3");
    expect(pyRepr([1])).toBe("[1]");
  });

  it("porządek po punktach kodowych", () => {
    expect(["b", "a/b", "a", "B"].sort(compareCodePoints)).toEqual(["B", "a", "a/b", "b"]);
    expect(compareCodePoints("\u{1F600}", "\uFF5E")).toBeGreaterThan(0); // spoza BMP > znak BMP
    expect(compareCodePoints("a", "a")).toBe(0);
  });
});
