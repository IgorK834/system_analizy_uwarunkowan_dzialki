import { createHash } from "node:crypto";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  analyzeParcel,
  ApiError,
  ANALYSIS_TOKEN_HEADER,
  createAnalysisLinks,
  getAddressSuggestions,
  getCurrentPogTileState,
  getAnalysisAnnex,
  getAnalysisAuditPackage,
  getAnalysisExport,
  getAnalysisExportPath,
  getAnalysisReport,
  getPogAreaSummary,
  getPogCommuneState,
  getPogCoverage,
  getPogFeatureDetails,
  getPreviewSources,
  parseRetryAfter,
  rateLimitMessage,
  resumeAnalysis,
  searchAddresses,
} from "@/lib/api";
import { buildAnalyzeResponse } from "@/test/fixtures";
import {
  buildPogAreaSummary,
  buildPogCoverage,
  buildPogFeatureDetails,
  buildPogState,
} from "@/test/pogFixtures";

const fetchMock = vi.fn<typeof fetch>();

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function pdfResponse(content = "%PDF-1.7 test") {
  return new Response(content, {
    status: 200,
    headers: { "Content-Type": "application/pdf" },
  });
}

const ZIP_BYTES = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 1, 2, 3, 4, 5, 6]);
const ZIP_SHA = createHash("sha256").update(ZIP_BYTES).digest("hex");

function zipResponse(headers: Record<string, string> = {}, body: BodyInit = ZIP_BYTES) {
  return new Response(body, {
    status: 200,
    headers: { "Content-Type": "application/zip", ...headers },
  });
}

describe("klient API", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test/");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("wysyła analizę jako JSON bez parametru cache, gdy opcji nie podano", async () => {
    const response = buildAnalyzeResponse();
    fetchMock.mockResolvedValue(jsonResponse(response));

    await expect(
      analyzeParcel({ method: "map", lon: 19.5, lat: 52.1 }),
    ).resolves.toEqual(response);

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/analyze",
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method: "map", lon: 19.5, lat: 52.1 }),
      }),
    );
  });

  it.each([true, false])(
    "przekazuje force_refresh=%s i sygnał anulowania",
    async (forceRefresh) => {
      fetchMock.mockResolvedValue(jsonResponse(buildAnalyzeResponse()));
      const controller = new AbortController();

      await analyzeParcel(
        { method: "parcel_id", parcel_identifier: "12345" },
        { forceRefresh, signal: controller.signal },
      );

      expect(fetchMock).toHaveBeenCalledWith(
        `https://api.example.test/analyze?force_refresh=${String(forceRefresh)}`,
        expect.objectContaining({ signal: controller.signal }),
      );
    },
  );

  it("wysyła wznowienie analizy jako JSON do /analyze/resume", async () => {
    const response = buildAnalyzeResponse({ status: "complete" });
    fetchMock.mockResolvedValue(jsonResponse(response));

    await expect(
      resumeAnalysis({
        analysis_id: 42,
        access_token: "token-42",
        zone_symbol: "230_U",
      }),
    ).resolves.toEqual(response);

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/analyze/resume",
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          analysis_id: 42,
          access_token: "token-42",
          zone_symbol: "230_U",
        }),
      }),
    );
  });

  it("pobiera rejestr źródeł podglądowych z własnego backendu", async () => {
    const sources = [
      {
        source_key: "kiut",
        label: "Uzbrojenie terenu",
        attribution: "KIUT, GUGiK",
        min_zoom: 17,
        max_zoom: 20,
        tile_size: 512,
        tile_url_template: "/api/v1/map/tiles/kiut/{z}/{x}/{y}.png",
        legal_note: "Podgląd poglądowy.",
        info_url: "https://example.test/kiut",
        catalog_status: "production",
      },
    ];
    fetchMock.mockResolvedValue(jsonResponse(sources));
    const controller = new AbortController();

    await expect(
      getPreviewSources({ signal: controller.signal }),
    ).resolves.toEqual(sources);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/api/v1/map/preview-sources",
      expect.objectContaining({ method: "GET", signal: controller.signal }),
    );
  });

  it("pomija podkład ortofotomapy i nieznane źródła na liście nakładek (AU-305)", async () => {
    const overlay = { source_key: "mpzp", kind: "overlay", label: "MPZP" };
    const legacy = { source_key: "kiut", label: "KIUT" };
    fetchMock.mockResolvedValueOnce(
      jsonResponse([
        overlay,
        { source_key: "orto", kind: "basemap", label: "Ortofotomapa" },
        { source_key: "nowe", kind: "overlay", label: "Przyszłe" },
        legacy,
      ]),
    );

    await expect(getPreviewSources()).resolves.toEqual([overlay, legacy]);
  });

  it("pobiera metadane bieżącego stanu krajowego POG, a 404 zamienia na brak danych", async () => {
    const state = buildPogState();
    fetchMock.mockResolvedValueOnce(jsonResponse(state));
    await expect(getCurrentPogTileState()).resolves.toEqual(state);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/api/v1/map/pog/state",
      expect.objectContaining({ method: "GET" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Brak zaimportowanych planów ogólnych." }, 404));
    await expect(getCurrentPogTileState()).resolves.toBeNull();

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "awaria" }, 500));
    await expect(getCurrentPogTileState()).rejects.toMatchObject({ status: 500 });
  });

  it("BK-404: pobiera szczegóły obiektu ze stanu krajowego, kodując identyfikator APP jako jeden segment", async () => {
    const details = buildPogFeatureDetails();
    fetchMock.mockResolvedValueOnce(jsonResponse(details));
    await expect(getPogFeatureDetails(42, "PL.ZIPPZP.10011/226401-POG/1POG-100SU")).resolves.toEqual(
      details,
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/api/v1/map/pog/states/42/features/PL.ZIPPZP.10011%2F226401-POG%2F1POG-100SU",
      expect.objectContaining({ method: "GET" }),
    );
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Obiekt nie należy do stanu." }, 404));
    await expect(getPogFeatureDetails(42, "x")).rejects.toMatchObject({ status: 404 });
  });

  it("BK-405: agregat aktu albo gminy; 404 to brak agregatu, nie błąd", async () => {
    const summary = buildPogAreaSummary();
    fetchMock.mockResolvedValueOnce(jsonResponse(summary));
    await expect(getPogAreaSummary(42, { actId: "PL.ZIPPZP.10011/226401-POG/1POG" })).resolves.toEqual(
      summary,
    );
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/api/v1/map/pog/states/42/summary?act_id=PL.ZIPPZP.10011%2F226401-POG%2F1POG",
      expect.objectContaining({ method: "GET" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "brak" }, 404));
    await expect(getPogAreaSummary(42, { teryt: "226401", edition: "project" })).resolves.toBeNull();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/api/v1/map/pog/states/42/summary?teryt=226401&edition=project",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "awaria" }, 500));
    await expect(getPogAreaSummary(42, { actId: "A" })).rejects.toMatchObject({ status: 500 });
  });

  it("issue 301: pokrycie krajowe z filtrami i stan jednej gminy po kodzie TERC", async () => {
    const coverage = buildPogCoverage();
    fetchMock.mockResolvedValueOnce(jsonResponse(coverage));
    await expect(getPogCoverage()).resolves.toEqual(coverage);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/api/v1/coverage/pog",
      expect.objectContaining({ method: "GET" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse(coverage));
    await getPogCoverage({ status: "in_ru_not_imported", q: " Bielsko ", voivodeship: "śląskie" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/api/v1/coverage/pog?status=in_ru_not_imported&q=Bielsko&voivodeship=%C5%9Bl%C4%85skie",
      expect.anything(),
    );

    const lookup = { terc: "246101", status: "in_ru_not_imported", catalog_synced_at: null, detail: "x" };
    fetchMock.mockResolvedValueOnce(jsonResponse(lookup));
    await expect(getPogCommuneState(" 246101 ")).resolves.toEqual(lookup);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/api/v1/coverage/pog/commune/246101",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("pobiera i weryfikuje raport PDF zapisanej analizy", async () => {
    fetchMock.mockResolvedValue(pdfResponse());
    const controller = new AbortController();

    const report = await getAnalysisReport(42, {
      accessToken: "tok/en+1",
      signal: controller.signal,
    });

    expect(report.type).toBe("application/pdf");
    expect(report.size).toBeGreaterThan(4);
    expect(new TextDecoder().decode(await report.slice(0, 4).arrayBuffer())).toBe(
      "%PDF",
    );
    // AU-012: token idzie nagłówkiem, nie w adresie (logi dostępu, Referer).
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/report/42",
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/pdf", "X-Analysis-Token": "tok/en+1" },
        signal: controller.signal,
      }),
    );
  });

  it("wydaje krótkotrwałe linki do raportu i pakietu z tokenem w nagłówku", async () => {
    const links = {
      analysis_id: 42,
      purpose: "download",
      access_token: "v2.1900000000.k1.sig",
      expires_at: "2030-03-17T17:46:40Z",
      expires_in_seconds: 900,
      report_url: "/report/42?access_token=v2.1900000000.k1.sig",
      audit_package_url: "/report/42/audit.zip?access_token=v2.1900000000.k1.sig",
    };
    fetchMock.mockImplementation(async () => jsonResponse(links));

    await expect(createAnalysisLinks(42, "tok-42")).resolves.toEqual(links);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/analyze/42/links",
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json", [ANALYSIS_TOKEN_HEADER]: "tok-42" },
        body: JSON.stringify({ purpose: "download" }),
      }),
    );

    await createAnalysisLinks(42, "tok-42", { purpose: "share" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/analyze/42/links",
      expect.objectContaining({ body: JSON.stringify({ purpose: "share" }) }),
    );
  });

  it("zgłasza błąd wydania linku, gdy token wygasł (403)", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: "Brak dostępu do tej analizy." }, 403));

    await expect(createAnalysisLinks(42, "stary")).rejects.toMatchObject({ status: 403 });
  });

  it("pobiera załącznik techniczny z tego samego snapshotu: osobny adres, token w nagłówku, komunikaty o załączniku", async () => {
    fetchMock.mockResolvedValue(pdfResponse());

    const annex = await getAnalysisAnnex(42, { accessToken: "tok/en+1" });

    expect(annex.type).toBe("application/pdf");
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/report/42/annex",
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/pdf", "X-Analysis-Token": "tok/en+1" },
      }),
    );
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "x" }, 403));
    await expect(getAnalysisAnnex(42)).rejects.toThrow("Dostęp do załącznika technicznego");
  });

  it("pobiera raport bez tokenu, gdy analiza go nie zwróciła", async () => {
    fetchMock.mockResolvedValue(pdfResponse());

    await getAnalysisReport(42);

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/report/42",
      expect.anything(),
    );
  });

  it("mapuje 403 i 429 raportu na czytelne komunikaty", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "x" }, 403));
    await expect(getAnalysisReport(42)).rejects.toThrow("wygasł lub jest nieprawidłowy");

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "x" }, 429));
    await expect(getAnalysisReport(42)).rejects.toThrow("Zbyt wiele żądań");
  });

  it("odrzuca udaną odpowiedź raportu, która nie jest PDF", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ status: "ok" }));

    await expect(getAnalysisReport(42)).rejects.toThrow(
      "nieprawidłowym formacie",
    );
  });

  it("odrzuca raport bez sygnatury %PDF", async () => {
    fetchMock.mockResolvedValue(
      new Response("not-a-pdf", {
        status: 200,
        headers: { "Content-Type": "application/pdf" },
      }),
    );

    await expect(getAnalysisReport(42)).rejects.toThrow(
      "nie jest prawidłowym dokumentem PDF",
    );
  });

  it("mapuje brak zapisanej analizy na błąd raportu 404", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ detail: "Analiza nie istnieje." }, 404),
    );

    await expect(getAnalysisReport(404)).rejects.toMatchObject({
      status: 404,
      message: expect.stringContaining("Nie znaleziono zapisanej analizy"),
    });
  });

  it("mapuje awarię sieci raportu i zachowuje jego AbortError", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("network down"));
    await expect(getAnalysisReport(42)).rejects.toMatchObject({ status: 0 });

    const abortError = new DOMException("aborted", "AbortError");
    fetchMock.mockRejectedValueOnce(abortError);
    await expect(getAnalysisReport(42)).rejects.toBe(abortError);
  });

  it("koduje zapytanie geokodowania i zwraca kontrakt sugestii", async () => {
    const geocode = {
      query: "Łódź, Piotrkowska 1",
      suggestions: [],
      total_returned: 0,
    };
    fetchMock.mockResolvedValue(jsonResponse(geocode));

    await expect(
      getAddressSuggestions("Łódź, Piotrkowska 1"),
    ).resolves.toEqual(geocode);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/geocode/suggest?q=%C5%81%C3%B3d%C5%BA%2C+Piotrkowska+1",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it.each([
    [422, { detail: [{ msg: "Pole jest wymagane" }] }, "Nieprawidłowe dane"],
    [503, { detail: { message: "Serwis ULDK nie odpowiada" } }, "chwilowo niedostępna"],
    [404, { detail: "Brak działki" }, "Nie znaleziono"],
    [500, { error: "INTERNAL" }, "Błąd po stronie serwera"],
  ])(
    "mapuje odpowiedź HTTP %s na bezpieczny ApiError",
    async (status, body, expectedMessage) => {
      fetchMock.mockResolvedValue(jsonResponse(body, status as number));

      const promise = analyzeParcel({
        method: "address",
        query: "Warszawa",
        selected_lon: 21.012,
        selected_lat: 52.23,
      });

      await expect(promise).rejects.toMatchObject({
        name: "ApiError",
        status,
      });
      await expect(promise).rejects.toThrow(expectedMessage as string);
    },
  );

  it("wyszukuje adresy przez /api/v1/search/addresses i zwraca wyniki", async () => {
    const payload = {
      query: "Marki",
      results: [
        {
          id: "hash:abc",
          label: "Marki, Andersa 1",
          match_ranges: [],
          point: { type: "Point", coordinates: [21.1, 52.32] },
          address_parts: {
            country: "Polska",
            voivodeship: null,
            county: null,
            municipality: null,
            city: "Marki",
            street: "Andersa",
            house_number: "1",
          },
          result_type: "house_number",
          confidence: 0.9,
          source: { source_id: "emuia_uug", attribution: "GUGiK / EMUiA" },
        },
      ],
      total_returned: 1,
    };
    fetchMock.mockResolvedValue(jsonResponse(payload));

    const result = await searchAddresses("Marki", {
      limit: 5,
      bias: { lon: 21.1, lat: 52.3 },
      bbox: [21, 52, 21.2, 52.4],
    });

    expect(result.total_returned).toBe(1);
    expect(result.results[0].id).toBe("hash:abc");
    const requestedUrl = String(fetchMock.mock.calls[0][0]);
    expect(requestedUrl).toContain("/api/v1/search/addresses");
    expect(requestedUrl).toContain("q=Marki");
    expect(requestedUrl).toContain("limit=5");
    expect(requestedUrl).toContain("bias_lon=21.1");
    expect(requestedUrl).toContain("bias_lat=52.3");
    expect(requestedUrl).toContain("bbox=21%2C52%2C21.2%2C52.4");
  });

  it("mapuje błąd wyszukiwarki adresów na ApiError", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: "SOURCE_UNAVAILABLE", detail: "x" }, 503));
    await expect(searchAddresses("Marki")).rejects.toMatchObject({
      name: "ApiError",
      status: 503,
    });
  });

  it("zgłasza nieprawidłowy format udanej odpowiedzi", async () => {
    fetchMock.mockResolvedValue(new Response("not-json", { status: 200 }));

    await expect(
      analyzeParcel({ method: "map", lon: 19, lat: 52 }),
    ).rejects.toThrow("nieprawidłowym formacie");
  });

  it("mapuje błąd sieci, ale zachowuje AbortError", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("network down"));
    await expect(getAddressSuggestions("Warszawa")).rejects.toEqual(
      expect.objectContaining({ status: 0 }),
    );

    const abortError = new DOMException("aborted", "AbortError");
    fetchMock.mockRejectedValueOnce(abortError);
    await expect(getAddressSuggestions("Warszawa")).rejects.toBe(abortError);
  });

  it("ApiError zachowuje status i nazwę błędu", () => {
    const error = new ApiError(418, "Test");

    expect(error).toMatchObject({ name: "ApiError", status: 418, message: "Test" });
  });

  describe("błędy HTTP z request_id (AU-003)", () => {
    const REQUEST_ID = "5d0c2f3e-6f0e-4b61-9d57-0c5c1f4a1b3e";
    const analyzePayload = { method: "map", lon: 19.5, lat: 52.1 } as const;

    function errorResponse(
      status: number,
      body: unknown,
      headers: Record<string, string> = {},
    ): Response {
      return new Response(typeof body === "string" ? body : JSON.stringify(body), {
        status,
        headers: {
          "Content-Type": typeof body === "string" ? "text/plain" : "application/json",
          ...headers,
        },
      });
    }

    async function failure(response: Response | Error): Promise<ApiError> {
      if (response instanceof Error) {
        fetchMock.mockRejectedValueOnce(response);
      } else {
        fetchMock.mockResolvedValueOnce(response);
      }
      const error = await analyzeParcel(analyzePayload).then(
        () => {
          throw new Error("oczekiwano odrzucenia");
        },
        (caught: unknown) => caught,
      );
      expect(error).toBeInstanceOf(ApiError);
      return error as ApiError;
    }

    it("422: nieprawidłowe dane z komunikatem pola, bez kodu zgłoszenia", async () => {
      const error = await failure(
        errorResponse(422, { detail: [{ msg: "Pole jest wymagane" }] }),
      );

      expect(error.status).toBe(422);
      expect(error.message).toBe("Nieprawidłowe dane wejściowe. Pole jest wymagane");
    });

    it("429: komunikat z czasem z Retry-After i polem retryAfterSeconds", async () => {
      const error = await failure(
        errorResponse(
          429,
          { error: "RATE_LIMITED", detail: "Przekroczono limit zapytań.", request_id: REQUEST_ID },
          { "Retry-After": "30" },
        ),
      );

      expect(error).toMatchObject({ status: 429, code: "RATE_LIMITED", retryAfterSeconds: 30 });
      expect(error.message).toBe("Zbyt wiele żądań. Spróbuj ponownie za 30 s.");
    });

    it("429 bez Retry-After: komunikat bez czasu i bez retryAfterSeconds", async () => {
      const error = await failure(errorResponse(429, { detail: "limit" }));

      expect(error.retryAfterSeconds).toBeNull();
      expect(error.message).toBe("Zbyt wiele żądań. Spróbuj ponownie za chwilę.");
    });

    it("500: błąd po stronie serwera z kodem zgłoszenia i bez zachęty do ponawiania", async () => {
      const error = await failure(
        errorResponse(500, {
          error: "INTERNAL_ERROR",
          detail: "Wystąpił nieoczekiwany błąd po stronie serwera. Podaj kod zgłoszenia operatorowi.",
          section: null,
          request_id: REQUEST_ID,
        }),
      );

      expect(error).toMatchObject({ status: 500, code: "INTERNAL_ERROR", requestId: REQUEST_ID });
      expect(error.message).toBe(`Błąd po stronie serwera. Kod zgłoszenia: ${REQUEST_ID}.`);
      expect(error.message).not.toMatch(/ponów|ponownie|spróbuj/i);
      expect(error.message).not.toContain("połączyć");
    });

    it("500 bez JSON-a (np. odpowiedź proxy) bierze identyfikator z nagłówka X-Request-ID", async () => {
      const error = await failure(
        errorResponse(500, "Internal Server Error", { "X-Request-ID": REQUEST_ID }),
      );

      expect(error.requestId).toBe(REQUEST_ID);
      expect(error.message).toBe(`Błąd po stronie serwera. Kod zgłoszenia: ${REQUEST_ID}.`);
    });

    it("500 bez żadnego identyfikatora nie zmyśla kodu zgłoszenia", async () => {
      const error = await failure(errorResponse(500, "Internal Server Error"));

      expect(error.requestId).toBeNull();
      expect(error.message).toBe("Błąd po stronie serwera.");
    });

    it("odrzuca identyfikator, który nie wygląda jak X-Request-ID (nie wstawia go do komunikatu)", async () => {
      const error = await failure(
        errorResponse(500, { error: "INTERNAL_ERROR", detail: "x", request_id: "<script>alert(1)</script>" }),
      );

      expect(error.requestId).toBeNull();
      expect(error.message).toBe("Błąd po stronie serwera.");
    });

    it("502: źródło zwróciło nieczytelną odpowiedź, z kodem zgłoszenia", async () => {
      const error = await failure(
        errorResponse(502, {
          error: "UPSTREAM_INVALID_RESPONSE",
          detail: "Usługa zewnętrzna zwróciła odpowiedź w nieoczekiwanym formacie.",
          request_id: REQUEST_ID,
        }),
      );

      expect(error).toMatchObject({ status: 502, code: "UPSTREAM_INVALID_RESPONSE" });
      expect(error.message).toBe(
        `Zewnętrzne źródło danych zwróciło odpowiedź, której nie da się odczytać. Kod zgłoszenia: ${REQUEST_ID}.`,
      );
    });

    it("503: usługa chwilowo niedostępna z komunikatem źródła", async () => {
      const error = await failure(
        errorResponse(503, {
          error: "UPSTREAM_UNAVAILABLE",
          detail: "Usługa ULDK jest niedostępna po 3 próbach.",
          request_id: REQUEST_ID,
        }),
      );

      expect(error.message).toBe(
        `Usługa analizy jest chwilowo niedostępna. Usługa ULDK jest niedostępna po 3 próbach. Kod zgłoszenia: ${REQUEST_ID}.`,
      );
    });

    it("503 PERSISTENCE_FAILED to błąd zapisu po stronie serwera, nie chwilowa niedostępność", async () => {
      const error = await failure(
        errorResponse(503, {
          error: "PERSISTENCE_FAILED",
          detail: "Nie udało się zapisać wyniku analizy.",
          request_id: REQUEST_ID,
        }),
      );

      expect(error.code).toBe("PERSISTENCE_FAILED");
      expect(error.message).toBe(`Nie udało się zapisać wyniku analizy. Kod zgłoszenia: ${REQUEST_ID}.`);
      expect(error.message).not.toContain("chwilowo");
    });

    it("404 z brakiem działki zachowuje komunikat źródła", async () => {
      const error = await failure(
        errorResponse(404, {
          error: "PARCEL_NOT_FOUND",
          detail: "ULDK nie zwróciło działki dla tej lokalizacji (brak działki albo chwilowy błąd źródła)",
          request_id: REQUEST_ID,
        }),
      );

      expect(error.message).toBe(
        "Nie znaleziono działki lub adresu. ULDK nie zwróciło działki dla tej lokalizacji (brak działki albo chwilowy błąd źródła)",
      );
    });

    it("0: tylko odrzucony fetch to brak sieci", async () => {
      const error = await failure(new TypeError("Failed to fetch"));

      expect(error).toMatchObject({ status: 0, code: null, requestId: null });
      expect(error.message).toBe(
        "Nie udało się połączyć z usługą. Sprawdź połączenie i spróbuj ponownie.",
      );
    });

    it("5xx nie wygląda jak awaria sieci (komunikat serwera, nie „Sprawdź połączenie”)", async () => {
      const error = await failure(errorResponse(500, { error: "INTERNAL_ERROR", detail: "x", request_id: REQUEST_ID }));

      expect(error.message).not.toContain("Sprawdź połączenie");
      expect(error.status).not.toBe(0);
    });

    it("raport PDF i pakiet audytowy: 5xx z kodem zgłoszenia i zachowanymi metadanymi", async () => {
      fetchMock.mockResolvedValueOnce(
        errorResponse(500, { error: "INTERNAL_ERROR", detail: "x", request_id: REQUEST_ID }),
      );
      await expect(getAnalysisReport(42)).rejects.toMatchObject({
        status: 500,
        requestId: REQUEST_ID,
        message: `Nie udało się wygenerować raportu PDF. Kod zgłoszenia: ${REQUEST_ID}.`,
      });

      fetchMock.mockResolvedValueOnce(
        errorResponse(500, "oops", { "X-Request-ID": REQUEST_ID }),
      );
      await expect(getAnalysisAuditPackage(42)).rejects.toMatchObject({
        status: 500,
        requestId: REQUEST_ID,
        message: `Nie udało się przygotować pakietu audytowego. Kod zgłoszenia: ${REQUEST_ID}.`,
      });
    });

    it("ApiError ma metadane domyślnie puste", () => {
      expect(new ApiError(503, "x")).toMatchObject({
        code: null,
        requestId: null,
        retryAfterSeconds: null,
      });
    });

    describe("parseRetryAfter i rateLimitMessage", () => {
      const now = Date.parse("2026-10-06T12:00:00Z");

      it.each([
        [null, null],
        ["", null],
        ["12", 12],
        [" 7 ", 7],
        ["0", 0],
        ["abc", null],
        ["-5", null],
        ["Tue, 06 Oct 2026 12:00:30 GMT", 30],
        ["Tue, 06 Oct 2026 11:59:00 GMT", 0],
      ])("Retry-After %j → %j", (value, expected) => {
        expect(parseRetryAfter(value, now)).toBe(expected);
      });

      it.each([
        [null, "Zbyt wiele żądań. Spróbuj ponownie za chwilę."],
        [45, "Zbyt wiele żądań. Spróbuj ponownie za 45 s."],
        [0, "Limit żądań został odnowiony — możesz ponowić próbę."],
      ])("komunikat limitu dla %j", (seconds, expected) => {
        expect(rateLimitMessage(seconds)).toBe(expected);
      });
    });
  });

  describe("pliki do pobrania z obrysem (AU-210)", () => {
    const CSV = "nr,czesc\r\n1,1\r\n";
    const CSV_SHA = createHash("sha256").update(CSV).digest("hex");

    function exportResponse(headers: Record<string, string> = {}, body: BodyInit = CSV, status = 200) {
      return new Response(body, { status, headers: { "Content-Type": "text/csv; charset=utf-8", ...headers } });
    }

    it("buduje ścieżkę bez tokenu w adresie", () => {
      expect(getAnalysisExportPath(42, "csv", 2180)).toBe("/analyze/42/export/csv?crs=2180");
    });

    it("pobiera plik z tokenem w nagłówku, nazwą z Content-Disposition i weryfikuje sumę SHA-256", async () => {
      fetchMock.mockResolvedValue(
        exportResponse({
          "Content-Disposition": 'attachment; filename="analiza_42_obrys_punkty_2180.csv"',
          "X-Export-SHA256": CSV_SHA.toUpperCase(),
        }),
      );
      const download = await getAnalysisExport(42, "csv", 2180, { accessToken: "tok/en+1" });
      expect(fetchMock).toHaveBeenCalledWith(
        "https://api.example.test/analyze/42/export/csv?crs=2180",
        expect.objectContaining({ method: "GET", headers: { Accept: "text/csv", "X-Analysis-Token": "tok/en+1" } }),
      );
      expect(download.filename).toBe("analiza_42_obrys_punkty_2180.csv");
      expect(download.sha256).toBe(CSV_SHA);
      expect(await download.blob.text()).toBe(CSV);
    });

    it("bez nagłówków podaje nazwę zastępczą i liczy sumę lokalnie", async () => {
      fetchMock.mockResolvedValue(exportResponse());
      const download = await getAnalysisExport(7, "gpx", 4326);
      expect(download.filename).toBe("analiza_7_obrys_punkty_4326.gpx");
      expect(download.sha256).toBe(CSV_SHA);
    });

    it("odrzuca plik o innej sumie niż deklarowana i pusty plik", async () => {
      fetchMock.mockResolvedValue(exportResponse({ "X-Export-SHA256": "0".repeat(64) }));
      await expect(getAnalysisExport(42, "csv", 4326)).rejects.toThrow("różni się od sumy podanej");
      fetchMock.mockResolvedValue(exportResponse({}, ""));
      await expect(getAnalysisExport(42, "csv", 4326)).rejects.toThrow("pusty plik");
    });

    it.each([
      [404, { detail: "x" }, /Nie znaleziono zapisanej analizy/],
      [403, { detail: "x" }, /wygasł lub jest nieprawidłowy/],
      [422, { detail: "Format GPX jest zdefiniowany wyłącznie w WGS84." }, /nie jest dostępny w wybranym układzie. Format GPX/],
      [429, { detail: "x" }, /Zbyt wiele żądań plików/],
      [500, { error: "INTERNAL_ERROR", detail: "x", request_id: "req-12345678" }, /Nie udało się przygotować pliku. Kod zgłoszenia: req-12345678/],
      [400, { detail: "zły" }, /Nie udało się przygotować pliku. zły/],
    ])("mapuje status %s na czytelny komunikat", async (status, body, message) => {
      fetchMock.mockResolvedValue(jsonResponse(body, status));
      await expect(getAnalysisExport(42, "gpx", 2180)).rejects.toMatchObject({ status, message: expect.stringMatching(message) });
    });

    it("błąd sieci to ApiError(0), a przerwanie przechodzi bez zmian", async () => {
      fetchMock.mockRejectedValue(new TypeError("offline"));
      await expect(getAnalysisExport(42, "csv", 4326)).rejects.toMatchObject({ status: 0 });
      fetchMock.mockRejectedValue(new DOMException("przerwano", "AbortError"));
      await expect(getAnalysisExport(42, "csv", 4326)).rejects.toMatchObject({ name: "AbortError" });
    });

    it("błąd HTTP bez ciała JSON też daje komunikat", async () => {
      fetchMock.mockResolvedValue(new Response("<html>", { status: 502 }));
      await expect(getAnalysisExport(42, "csv", 4326)).rejects.toMatchObject({ status: 502 });
    });
  });

  describe("teren złożony (AU-211)", () => {
    it("wysyła metodę parcels i polygon bez zmian oraz usuwa szum „Value error” z komunikatu 422", async () => {
      fetchMock.mockResolvedValue(jsonResponse({ detail: [{ msg: "Value error, Podano 21 działek; limit to 20." }] }, 422));
      await expect(
        analyzeParcel({ method: "parcels", parcel_identifiers: ["a", "b"] }),
      ).rejects.toMatchObject({ status: 422, message: "Nieprawidłowe dane wejściowe. Podano 21 działek; limit to 20." });
      const body = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
      expect(body).toEqual({ method: "parcels", parcel_identifiers: ["a", "b"] });
      fetchMock.mockResolvedValue(jsonResponse({ detail: "Wielokąt jest nieprawidłowy: obrys przecina sam siebie." }, 422));
      await expect(
        analyzeParcel({ method: "polygon", geometry: { type: "Polygon", coordinates: [[[21, 52], [21, 52.1], [21.1, 52], [21, 52]]] } }),
      ).rejects.toMatchObject({ message: expect.stringContaining("przecina sam siebie") });
    });
  });

  describe("pakiet audytowy (BK-505)", () => {
    it("pobiera ZIP z tokenem, zwraca sumę z nagłówka i wersję eksportera", async () => {
      fetchMock.mockResolvedValue(
        zipResponse({
          "X-Audit-Package-SHA256": ZIP_SHA,
          "X-Audit-Exporter-Version": "audit-exporter/1.0.0",
        }),
      );
      const controller = new AbortController();

      const download = await getAnalysisAuditPackage(42, {
        accessToken: "tok/en+1",
        signal: controller.signal,
      });

      expect(download.blob.size).toBe(ZIP_BYTES.length);
      expect(download.sha256).toBe(ZIP_SHA);
      expect(download.exporterVersion).toBe("audit-exporter/1.0.0");
      expect(fetchMock).toHaveBeenCalledWith(
        "https://api.example.test/report/42/audit.zip",
        expect.objectContaining({
          method: "GET",
          headers: { Accept: "application/zip", "X-Analysis-Token": "tok/en+1" },
          signal: controller.signal,
        }),
      );
    });

    it("pobiera bez tokenu i liczy sumę lokalnie, gdy serwer jej nie podał", async () => {
      fetchMock.mockResolvedValue(zipResponse());

      const download = await getAnalysisAuditPackage(7);

      expect(fetchMock).toHaveBeenCalledWith(
        "https://api.example.test/report/7/audit.zip",
        expect.anything(),
      );
      expect(download.sha256).toBe(ZIP_SHA);
      expect(download.exporterVersion).toBeNull();
    });

    it("odrzuca pakiet, którego suma różni się od sumy serwera", async () => {
      fetchMock.mockResolvedValue(zipResponse({ "X-Audit-Package-SHA256": "0".repeat(64) }));

      await expect(getAnalysisAuditPackage(42)).rejects.toThrow("różni się od sumy podanej");
    });

    it("bez SubtleCrypto zwraca sumę z nagłówka bez weryfikacji lokalnej", async () => {
      vi.stubGlobal("crypto", undefined);
      fetchMock.mockResolvedValue(zipResponse({ "X-Audit-Package-SHA256": ZIP_SHA.toUpperCase() }));

      const download = await getAnalysisAuditPackage(42);
      expect(download.sha256).toBe(ZIP_SHA);

      fetchMock.mockResolvedValue(zipResponse());
      expect((await getAnalysisAuditPackage(42)).sha256).toBeNull();
    });

    it("mapuje błędy HTTP na czytelne komunikaty", async () => {
      const cases: Array<[number, RegExp]> = [
        [403, /Dostęp do pakietu audytowego .* wygasł/],
        [404, /Nie znaleziono zapisanej analizy/],
        [413, /przekracza dopuszczalny rozmiar/],
        [429, /Zbyt wiele żądań pakietu/],
        [500, /Nie udało się przygotować pakietu audytowego/],
      ];
      for (const [status, message] of cases) {
        fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "x" }, status));
        await expect(getAnalysisAuditPackage(42)).rejects.toMatchObject({
          status,
          message: expect.stringMatching(message),
        });
      }
      fetchMock.mockResolvedValueOnce(new Response("nie json", { status: 500 }));
      await expect(getAnalysisAuditPackage(42)).rejects.toThrow("przygotować pakietu");
    });

    it("odrzuca odpowiedź, która nie jest ZIP-em", async () => {
      fetchMock.mockResolvedValueOnce(jsonResponse({ status: "ok" }));
      await expect(getAnalysisAuditPackage(42)).rejects.toThrow("nieprawidłowym formacie");

      fetchMock.mockResolvedValueOnce(zipResponse({}, "to nie jest zip"));
      await expect(getAnalysisAuditPackage(42)).rejects.toThrow("nie jest prawidłowym archiwum ZIP");

      fetchMock.mockResolvedValueOnce(zipResponse({}, new Uint8Array()));
      await expect(getAnalysisAuditPackage(42)).rejects.toThrow("nie jest prawidłowym archiwum ZIP");
    });

    it("mapuje awarię sieci i zachowuje AbortError", async () => {
      fetchMock.mockRejectedValueOnce(new TypeError("network down"));
      await expect(getAnalysisAuditPackage(42)).rejects.toMatchObject({ status: 0 });

      const abortError = new DOMException("aborted", "AbortError");
      fetchMock.mockRejectedValueOnce(abortError);
      await expect(getAnalysisAuditPackage(42)).rejects.toBe(abortError);
    });
  });
});

it("AU-108: wspólne pokrycie i zlecenie importu używają adresu API", async () => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://localhost:8000");
  fetchMock.mockReset();
  const { getCoverage, requestPogImport } = await import("@/lib/api");
  fetchMock.mockResolvedValueOnce(jsonResponse({ communes: {}, pog: {}, bdot10k: {} }));
  await getCoverage();
  expect(fetchMock).toHaveBeenLastCalledWith("http://localhost:8000/api/v1/coverage", expect.objectContaining({ method: "GET" }));
  fetchMock.mockResolvedValueOnce(jsonResponse({ status: "queued", detail: "w kolejce" }));
  expect((await requestPogImport("246101")).status).toBe("queued");
  expect(fetchMock).toHaveBeenLastCalledWith("http://localhost:8000/api/v1/coverage/pog/commune/246101/import", { method: "POST" });
  vi.unstubAllGlobals(); vi.unstubAllEnvs();
});

describe("#330: wyszukiwanie po gminie, obrębie i położeniu", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://localhost:8000");
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("odpytuje lokalny rejestr gmin i obrębów właściwymi adresami", async () => {
    const { getUnitIndexStatus, listUnitObreby, searchUnits, verifyParcelByUnit } = await import("@/lib/api");
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({ ready: true })));
    await getUnitIndexStatus();
    expect(fetchMock.mock.calls.at(-1)?.[0]).toBe("http://localhost:8000/api/v1/search/units/status");
    await searchUnits("Góra Kal");
    expect(fetchMock.mock.calls.at(-1)?.[0]).toBe("http://localhost:8000/api/v1/search/units?q=G%C3%B3ra+Kal&limit=10");
    await listUnitObreby("141801_4");
    expect(fetchMock.mock.calls.at(-1)?.[0]).toBe("http://localhost:8000/api/v1/search/units/141801_4/obreby");
    await verifyParcelByUnit("141801_4.0701", "23/8");
    expect(fetchMock.mock.calls.at(-1)?.[0]).toBe(
      "http://localhost:8000/api/v1/search/parcels/by-unit?obreb=141801_4.0701&number=23%2F8",
    );
  });

  it("położenie użytkownika trafia wyłącznie do ciała POST, nigdy do adresu URL", async () => {
    const { locateParcel } = await import("@/lib/api");
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({ status: "available" })));
    await locateParcel({ lat: 51.98913, lon: 21.21648, accuracyM: 9 });
    const [url, init] = fetchMock.mock.calls.at(-1) ?? [];
    expect(String(url)).toBe("http://localhost:8000/api/v1/search/parcels/locate");
    expect(String(url)).not.toMatch(/51\.9|21\.2/);
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ lat: 51.98913, lon: 21.21648, accuracy_m: 9 });
    await locateParcel({ lat: 1, lon: 2 });
    expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body)).accuracy_m).toBeNull();
  });

  it("503 z weryfikacji numeru to ApiError, a nie wynik „brak działki”", async () => {
    const { verifyParcelByUnit } = await import("@/lib/api");
    fetchMock.mockResolvedValue(jsonResponse({ error: "SOURCE_UNAVAILABLE", detail: "ULDK" }, 503));
    await expect(verifyParcelByUnit("141801_4.0701", "1")).rejects.toMatchObject({ status: 503, code: "SOURCE_UNAVAILABLE" });
  });
});
