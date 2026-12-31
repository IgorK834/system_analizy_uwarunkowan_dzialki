import {
  GENERAL_PROVISIONS_HEADING,
  GENERAL_PROVISIONS_INCOMPLETE,
  GENERAL_PROVISIONS_NOTE,
  GENERAL_PROVISION_BOUNDARY_NOTE,
  GENERAL_PROVISION_KIND_LABELS,
  generalProvisionScope,
  generalProvisionSections,
  generalProvisionValue,
} from "@/lib/mpzpGeneralProvisions";
import { verifiedHttpsHref } from "@/lib/safeLink";
import type { MpzpActGeneralProvisions } from "@/lib/types";

/** Przy tylu pozycjach w akcie grupy są od razu rozwinięte; dłuższe listy rozwija się po grupie. */
const OPEN_UP_TO = 6;

/**
 * Przepisy ogólne planu (parser 3.17): zasady dla całego planu, osobno od parametrów stref. Brak bloku nie oznacza,
 * że plan ich nie ma (tryb `legacy` ich nie czyta).
 */
export function MpzpGeneralProvisions({ acts }: { acts: MpzpActGeneralProvisions[] }) {
  const filled = acts.filter((act) => act.provisions.length > 0);
  if (filled.length === 0) return null;

  return (
    <div className="mpzp-general-provisions" data-testid="mpzp-general-provisions">
      <h4>{GENERAL_PROVISIONS_HEADING}</h4>
      <p className="manual-review" role="note">
        {GENERAL_PROVISIONS_NOTE} {GENERAL_PROVISIONS_INCOMPLETE}
      </p>
      {filled.map((act, actIndex) => {
        const name = act.resolution_number ?? act.act_identifier;
        const href = verifiedHttpsHref(act.document_url, act.document_url_verified);
        return (
          <div key={`${act.act_identifier ?? "akt"}-${actIndex}`} data-testid="mpzp-general-act">
            <p className="field-hint">
              Akt: {name ?? "nie ustalono"}
              {href && (
                <>
                  {" — "}
                  <a href={href} target="_blank" rel="noopener noreferrer">
                    tekst uchwały
                  </a>
                </>
              )}
            </p>
            {generalProvisionSections(act.provisions).map((section) => (
              <details key={section.key} open={act.provisions.length <= OPEN_UP_TO}>
                <summary>
                  {GENERAL_PROVISION_KIND_LABELS[section.kind]} ({section.provisions.length})
                  {section.context && <span className="field-hint"> — {section.context}</span>}
                </summary>
                {section.kind === "boundary_distance" && <p className="field-hint">{GENERAL_PROVISION_BOUNDARY_NOTE}</p>}
                <ul className="result-list">
                  {section.provisions.map((provision, index) => {
                    const scope = generalProvisionScope(provision);
                    return (
                      <li key={`${provision.char_start ?? index}-${index}`} className="result-item">
                        <p>
                          <strong>{generalProvisionValue(provision)}</strong>
                          {scope && ` — ${scope}`}
                        </p>
                        <blockquote className="field-hint">„{provision.quote}”</blockquote>
                        <p className="field-hint">
                          {provision.page_number != null ? `str. ${provision.page_number}` : "strona nieustalona"}
                          {provision.section_ref ? `, ${provision.section_ref}` : ""}
                        </p>
                      </li>
                    );
                  })}
                </ul>
              </details>
            ))}
          </div>
        );
      })}
    </div>
  );
}
