import path from "node:path";

import type { NextConfig } from "next";

// BK-403: frontend importuje wspólny artefakt prezentacji POG z
// ../shared/pog-presentation.json. Turbopack rozwiązuje wyłącznie pliki pod
// swoim korzeniem, dlatego korzeniem (i korzeniem śledzenia standalone) jest
// katalog repozytorium — w obrazie Docker /workspace.
const repoRoot = path.join(__dirname, "..");

const nextConfig: NextConfig = {
  output: "standalone",
  turbopack: { root: repoRoot },
  outputFileTracingRoot: repoRoot,
  // #332: adres `/a/{id}?t=<token>` niesie token dostępu — bez `Referer` do zasobów zewnętrznych i bez kopii w cache.
  // Caddy (deploy/Caddyfile) dopisuje własny `Referrer-Policy` tylko wtedy, gdy aplikacja go nie ustawi.
  async headers() {
    return [
      {
        source: "/a/:path*",
        headers: [
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Cache-Control", value: "private, no-store" },
          { key: "X-Robots-Tag", value: "noindex, nofollow" },
        ],
      },
    ];
  },
};

export default nextConfig;
