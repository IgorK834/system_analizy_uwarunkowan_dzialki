/**
 * Publiczny weryfikator paczki audytowej (#349, AU-503): port logiki `backend/scripts/verify_audit_package.py`.
 *
 * Wszystko dzieje się w przeglądarce — plik nie jest nigdzie wysyłany. Czytnik ZIP jest własny (centralny katalog,
 * metody „stored” i „deflate” przez `DecompressionStream`), a SHA-256 liczy Web Crypto. Treść paczki jest traktowana
 * wyłącznie jako bajty: nigdy nie jest wykonywana ani renderowana jako HTML.
 *
 * Ochrona przed bombami ZIP i zbyt dużymi plikami: limity rozmiaru archiwum, liczby wpisów, rozmiaru pliku i sumy
 * rozpakowanych bajtów (zgodne z limitami eksportera backendu), a rozpakowywanie jest przerywane po przekroczeniu
 * zadeklarowanego rozmiaru. Pliki spoza manifestu nie są w ogóle rozpakowywane.
 */

export const MANIFEST_NAME = "manifest.json";
export const SUPPORTED_SCHEMA = "audit-package/1";

/** Dokumentacja paczki audytowej (ADR-011, sekcja 5) w repozytorium projektu. */
export const AUDIT_DOCS_URL =
  "https://github.com/IgorK834/system_analizy_uwarunkowan_dzialki/blob/main/docs/adr/ADR-011-section-quality-matrix-and-audit-package.md";

/** Limity zgodne z domyślnymi limitami eksportera (`AUDIT_EXPORT_MAX_*`). */
export const MAX_ARCHIVE_BYTES = 64 * 1024 * 1024;
export const MAX_ENTRIES = 256;
export const MAX_FILE_BYTES = 32 * 1024 * 1024;
export const MAX_TOTAL_BYTES = 64 * 1024 * 1024;

const SAFE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}(\/[A-Za-z0-9][A-Za-z0-9._-]{0,63}){0,3}$/;
const SIG_EOCD = 0x06054b50;
const SIG_CENTRAL = 0x02014b50;
const SIG_LOCAL = 0x04034b50;

export type ProblemCode =
  | "unsafe_name"
  | "duplicate_entry"
  | "missing_manifest"
  | "manifest_unreadable"
  | "manifest_invalid"
  | "unsupported_schema"
  | "missing_file"
  | "bad_size"
  | "bad_hash"
  | "unreadable_entry"
  | "extra_file"
  | "package_hash";

export type Problem = {
  code: ProblemCode;
  /** Nazwa pliku, którego dotyczy problem (null dla problemów całej paczki). */
  file: string | null;
  /** Komunikat identyczny z komunikatem weryfikatora CLI (tam, gdzie CLI zgłasza ten problem). */
  message: string;
};

export type VerifyState = "ok" | "mismatch";

export type VerifyResult = {
  state: VerifyState;
  problems: Problem[];
  fileCount: number;
  /** Suma SHA-256 całego pliku ZIP (liczona w przeglądarce). */
  packageSha256: string;
  /**
   * `true`, gdy podano oczekiwaną sumę całej paczki (z nagłówka `X-Audit-Package-SHA256` lub od nadawcy) i została
   * sprawdzona. Bez niej zgodność z manifestem nie dowodzi, że paczka jest oryginałem (ktoś mógł podmienić pliki
   * i manifest razem).
   */
  packageHashChecked: boolean;
};

/** Błąd nieczytelnego albo odrzuconego przez limity archiwum (nie jest niezgodnością z manifestem). */
export class AuditArchiveError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "AuditArchiveError";
  }
}

export type VerifyOptions = {
  /** Oczekiwany SHA-256 całego pliku ZIP; pusty/pominięty = nie sprawdzaj. */
  expectedPackageSha256?: string | null;
  /** Wstrzyknięty dekompresor deflate-raw (testy); domyślnie `DecompressionStream`. */
  inflate?: (data: Uint8Array, maxBytes: number) => Promise<Uint8Array>;
};

// --- SHA-256 --------------------------------------------------------------------------------------------------------

export async function sha256Hex(data: Uint8Array): Promise<string> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) {
    throw new AuditArchiveError("Ta przeglądarka nie udostępnia Web Crypto (wymagane bezpieczne połączenie HTTPS albo localhost).");
  }
  const digest = await subtle.digest("SHA-256", data as Uint8Array<ArrayBuffer>);
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

// --- Formatowanie jak w Pythonie (`!r`), by komunikaty były identyczne z CLI --------------------------------------------

export function pyRepr(value: unknown): string {
  if (value === null || value === undefined) return "None";
  if (value === true) return "True";
  if (value === false) return "False";
  if (typeof value === "number") return String(value);
  if (typeof value === "string") {
    const quote = value.includes("'") && !value.includes('"') ? '"' : "'";
    let out = "";
    for (const char of value) {
      const code = char.codePointAt(0)!;
      if (char === "\\") out += "\\\\";
      else if (char === quote) out += `\\${quote}`;
      else if (char === "\n") out += "\\n";
      else if (char === "\r") out += "\\r";
      else if (char === "\t") out += "\\t";
      else if (code < 0x20 || code === 0x7f) out += `\\x${code.toString(16).padStart(2, "0")}`;
      else out += char;
    }
    return `${quote}${out}${quote}`;
  }
  return JSON.stringify(value);
}

/** Porządek po punktach kodowych (jak `sorted` w Pythonie), nie po jednostkach UTF-16. */
export function compareCodePoints(a: string, b: string): number {
  const left = Array.from(a);
  const right = Array.from(b);
  const length = Math.min(left.length, right.length);
  for (let index = 0; index < length; index++) {
    const diff = left[index].codePointAt(0)! - right[index].codePointAt(0)!;
    if (diff !== 0) return diff;
  }
  return left.length - right.length;
}

// --- Czytnik ZIP ----------------------------------------------------------------------------------------------------

export type ZipEntry = {
  name: string;
  method: number;
  compressedSize: number;
  size: number;
  localOffset: number;
  isDirectory: boolean;
};

function view(bytes: Uint8Array): DataView {
  return new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
}

function decodeName(raw: Uint8Array, utf8: boolean): string {
  if (utf8) return new TextDecoder("utf-8").decode(raw);
  // Bez flagi UTF-8 ZIP używa CP437; paczka audytowa ma wyłącznie nazwy ASCII, więc bajty spoza ASCII i tak są „niebezpieczne”.
  return Array.from(raw, (byte) => (byte < 0x80 ? String.fromCharCode(byte) : "\ufffd")).join("");
}

/** Odczyt centralnego katalogu ZIP z walidacją granic i limitów (bez rozpakowywania). */
export function listZipEntries(bytes: Uint8Array): ZipEntry[] {
  if (bytes.length > MAX_ARCHIVE_BYTES) {
    throw new AuditArchiveError(`Plik jest zbyt duży (limit ${MAX_ARCHIVE_BYTES / 1024 / 1024} MiB, jak w eksporcie paczki).`);
  }
  const dv = view(bytes);
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 22 - 0xffff); i--) {
    if (dv.getUint32(i, true) === SIG_EOCD) {
      end = i;
      break;
    }
  }
  if (end < 0) throw new AuditArchiveError("To nie jest archiwum ZIP (brak końca centralnego katalogu).");
  const disk = dv.getUint16(end + 4, true);
  const count = dv.getUint16(end + 10, true);
  const directorySize = dv.getUint32(end + 12, true);
  const directoryOffset = dv.getUint32(end + 16, true);
  if (count === 0xffff || directoryOffset === 0xffffffff || directorySize === 0xffffffff) {
    throw new AuditArchiveError("Archiwa ZIP64 nie są obsługiwane — paczka audytowa ich nie używa.");
  }
  if (disk !== 0 || dv.getUint16(end + 6, true) !== 0) throw new AuditArchiveError("Archiwa wielodyskowe nie są obsługiwane.");
  if (count > MAX_ENTRIES) {
    throw new AuditArchiveError(`Archiwum ma ${count} wpisów — limit to ${MAX_ENTRIES}.`);
  }
  if (directoryOffset + directorySize > end) throw new AuditArchiveError("Uszkodzony centralny katalog ZIP.");

  const entries: ZipEntry[] = [];
  let offset = directoryOffset;
  let declaredTotal = 0;
  for (let n = 0; n < count; n++) {
    if (offset + 46 > bytes.length || dv.getUint32(offset, true) !== SIG_CENTRAL) {
      throw new AuditArchiveError("Uszkodzony centralny katalog ZIP.");
    }
    const flags = dv.getUint16(offset + 8, true);
    const method = dv.getUint16(offset + 10, true);
    const compressedSize = dv.getUint32(offset + 20, true);
    const size = dv.getUint32(offset + 24, true);
    const nameLength = dv.getUint16(offset + 28, true);
    const extraLength = dv.getUint16(offset + 30, true);
    const commentLength = dv.getUint16(offset + 32, true);
    const localOffset = dv.getUint32(offset + 42, true);
    if (offset + 46 + nameLength > bytes.length) throw new AuditArchiveError("Uszkodzony centralny katalog ZIP.");
    if (flags & 0x1) throw new AuditArchiveError("Szyfrowane archiwa ZIP nie są obsługiwane.");
    if (compressedSize === 0xffffffff || size === 0xffffffff) {
      throw new AuditArchiveError("Archiwa ZIP64 nie są obsługiwane — paczka audytowa ich nie używa.");
    }
    const name = decodeName(bytes.subarray(offset + 46, offset + 46 + nameLength), (flags & 0x800) !== 0);
    const isDirectory = name.endsWith("/");
    if (!isDirectory) {
      if (method !== 0 && method !== 8) throw new AuditArchiveError(`Nieobsługiwana metoda kompresji ZIP: ${method}.`);
      if (size > MAX_FILE_BYTES) {
        throw new AuditArchiveError(`Plik ${pyRepr(name)} po rozpakowaniu przekracza limit ${MAX_FILE_BYTES / 1024 / 1024} MiB.`);
      }
      declaredTotal += size;
      if (declaredTotal > MAX_TOTAL_BYTES) {
        throw new AuditArchiveError(`Suma rozmiarów plików po rozpakowaniu przekracza limit ${MAX_TOTAL_BYTES / 1024 / 1024} MiB.`);
      }
    }
    entries.push({ name, method, compressedSize, size, localOffset, isDirectory });
    offset += 46 + nameLength + extraLength + commentLength;
  }
  return entries;
}

/** Domyślny dekompresor: `DecompressionStream("deflate-raw")` z twardym limitem bajtów wyjścia (obrona przed bombą). */
export async function inflateRaw(data: Uint8Array, maxBytes: number): Promise<Uint8Array> {
  if (typeof DecompressionStream === "undefined") {
    throw new AuditArchiveError("Ta przeglądarka nie obsługuje DecompressionStream — zaktualizuj przeglądarkę.");
  }
  const stream = new DecompressionStream("deflate-raw");
  // Zapis i odczyt idą równolegle (inaczej wypełniony bufor strumienia blokowałby zapis); błędy zapisu wychodzą przy odczycie.
  const writer = stream.writable.getWriter();
  void writer.write(data as Uint8Array<ArrayBuffer>).catch(() => undefined);
  void writer.close().catch(() => undefined);
  const reader = stream.readable.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.length;
      if (total > maxBytes) {
        await reader.cancel();
        throw new AuditArchiveError("Rozpakowany plik jest większy niż zadeklarowany w archiwum (podejrzenie bomby ZIP).");
      }
      chunks.push(value);
    }
  } catch (error) {
    if (error instanceof AuditArchiveError) throw error;
    throw new AuditArchiveError("Nie można rozpakować wpisu archiwum (uszkodzone dane).");
  }
  const out = new Uint8Array(total);
  let position = 0;
  for (const chunk of chunks) {
    out.set(chunk, position);
    position += chunk.length;
  }
  return out;
}

async function readEntry(
  bytes: Uint8Array,
  entry: ZipEntry,
  inflate: NonNullable<VerifyOptions["inflate"]>,
  budget: { remaining: number },
): Promise<Uint8Array> {
  const dv = view(bytes);
  const at = entry.localOffset;
  if (at + 30 > bytes.length || dv.getUint32(at, true) !== SIG_LOCAL) {
    throw new AuditArchiveError(`Uszkodzony nagłówek wpisu ${pyRepr(entry.name)}.`);
  }
  const start = at + 30 + dv.getUint16(at + 26, true) + dv.getUint16(at + 28, true);
  if (start + entry.compressedSize > bytes.length) {
    throw new AuditArchiveError(`Wpis ${pyRepr(entry.name)} wychodzi poza plik archiwum.`);
  }
  budget.remaining -= entry.size;
  if (budget.remaining < 0) {
    throw new AuditArchiveError(`Suma rozmiarów plików po rozpakowaniu przekracza limit ${MAX_TOTAL_BYTES / 1024 / 1024} MiB.`);
  }
  const raw = bytes.subarray(start, start + entry.compressedSize);
  const data = entry.method === 0 ? raw : await inflate(raw, entry.size);
  if (data.length !== entry.size) {
    throw new AuditArchiveError(`Rozmiar wpisu ${pyRepr(entry.name)} po rozpakowaniu nie zgadza się z centralnym katalogiem.`);
  }
  return data;
}

// --- Weryfikacja (port `verify`) ----------------------------------------------------------------------------------

type ManifestEntry = { name: string; bytes: number; sha256: string };

function parseManifestFiles(manifest: Record<string, unknown>): { entries: Map<string, ManifestEntry>; invalid: number[] } {
  const entries = new Map<string, ManifestEntry>();
  const invalid: number[] = [];
  const files = manifest.files ?? [];
  const list = Array.isArray(files) ? files : null;
  if (list === null) return { entries, invalid: [-1] };
  list.forEach((item, index) => {
    const entry = item as Record<string, unknown> | null;
    if (
      entry === null ||
      typeof entry !== "object" ||
      typeof entry.name !== "string" ||
      typeof entry.sha256 !== "string" ||
      typeof entry.bytes !== "number" ||
      !Number.isInteger(entry.bytes)
    ) {
      invalid.push(index);
      return;
    }
    entries.set(entry.name, { name: entry.name, bytes: entry.bytes, sha256: entry.sha256 });
  });
  return { entries, invalid };
}

/**
 * Sprawdza archiwum ZIP względem `manifest.json`: bezpieczne nazwy, obecność, rozmiar i SHA-256 każdego pliku, brak
 * plików spoza manifestu oraz (opcjonalnie) sumę całej paczki. Niezgodności zwraca jako listę; błędy odczytu i
 * przekroczenie limitów zgłasza jako `AuditArchiveError`.
 */
export async function verifyAuditArchive(archive: Uint8Array, options: VerifyOptions = {}): Promise<VerifyResult> {
  const inflate = options.inflate ?? inflateRaw;
  const problems: Problem[] = [];

  const expected = options.expectedPackageSha256?.trim() ?? "";
  const packageSha256 = await sha256Hex(archive);
  const packageHashChecked = expected !== "";
  if (packageHashChecked && packageSha256 !== expected.toLowerCase()) {
    problems.push({
      code: "package_hash",
      file: null,
      message: `zła suma SHA-256 całej paczki: ${packageSha256} ≠ ${expected}`,
    });
  }

  const files = listZipEntries(archive).filter((entry) => !entry.isDirectory);
  const byName = new Map<string, ZipEntry>();
  const seen = new Set<string>();
  for (const entry of files) {
    if (seen.has(entry.name)) {
      problems.push({ code: "duplicate_entry", file: entry.name, message: `zduplikowany wpis w archiwum: ${entry.name}` });
    }
    seen.add(entry.name);
    byName.set(entry.name, entry);
  }
  const names = [...byName.keys()].sort(compareCodePoints);
  const result = (): VerifyResult => ({
    state: problems.length === 0 ? "ok" : "mismatch",
    problems,
    fileCount: names.length,
    packageSha256,
    packageHashChecked,
  });

  for (const name of names) {
    if (!SAFE_NAME.test(name)) {
      problems.push({ code: "unsafe_name", file: name, message: `niebezpieczna nazwa wpisu: ${pyRepr(name)}` });
    }
  }
  const budget = { remaining: MAX_TOTAL_BYTES };
  const readByName = (name: string) => readEntry(archive, byName.get(name)!, inflate, budget);

  const manifestEntry = byName.get(MANIFEST_NAME);
  if (!manifestEntry) {
    problems.push({ code: "missing_manifest", file: MANIFEST_NAME, message: `brak ${MANIFEST_NAME}` });
    return result();
  }
  let manifest: unknown;
  try {
    manifest = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(await readByName(MANIFEST_NAME)));
  } catch (error) {
    if (error instanceof AuditArchiveError) throw error;
    problems.push({
      code: "manifest_unreadable",
      file: MANIFEST_NAME,
      message: `manifest nieczytelny: ${error instanceof Error ? error.message : String(error)}`,
    });
    return result();
  }
  if (manifest === null || typeof manifest !== "object" || Array.isArray(manifest)) {
    problems.push({ code: "manifest_invalid", file: MANIFEST_NAME, message: "manifest nieczytelny: oczekiwano obiektu JSON" });
    return result();
  }
  const document = manifest as Record<string, unknown>;
  if (document.schema_version !== SUPPORTED_SCHEMA) {
    problems.push({
      code: "unsupported_schema",
      file: MANIFEST_NAME,
      message: `nieobsługiwany schemat manifestu: ${pyRepr(document.schema_version ?? null)}`,
    });
  }

  const { entries: listed, invalid } = parseManifestFiles(document);
  for (const index of invalid) {
    problems.push({
      code: "manifest_invalid",
      file: MANIFEST_NAME,
      message: index < 0 ? "manifest nieczytelny: pole files nie jest listą" : `manifest nieczytelny: nieprawidłowy wpis files[${index}]`,
    });
  }
  for (const name of [...listed.keys()].sort(compareCodePoints)) {
    const entry = listed.get(name)!;
    if (!byName.has(name)) {
      problems.push({ code: "missing_file", file: name, message: `brak pliku z manifestu: ${name}` });
      continue;
    }
    const data = await readByName(name);
    if (data.length !== entry.bytes) {
      problems.push({ code: "bad_size", file: name, message: `zły rozmiar ${name}: ${data.length} ≠ ${entry.bytes}` });
    }
    if ((await sha256Hex(data)) !== entry.sha256) {
      problems.push({ code: "bad_hash", file: name, message: `zła suma SHA-256: ${name}` });
    }
  }
  for (const name of names) {
    if (!listed.has(name) && name !== MANIFEST_NAME) {
      problems.push({ code: "extra_file", file: name, message: `plik spoza manifestu: ${name}` });
    }
  }
  return result();
}

/** Bajty pliku wybranego przez użytkownika (z limitem rozmiaru sprawdzonym przed odczytem). */
export async function readFileBytes(file: Blob): Promise<Uint8Array> {
  if (file.size > MAX_ARCHIVE_BYTES) {
    throw new AuditArchiveError(`Plik jest zbyt duży (limit ${MAX_ARCHIVE_BYTES / 1024 / 1024} MiB, jak w eksporcie paczki).`);
  }
  return new Uint8Array(await file.arrayBuffer());
}
