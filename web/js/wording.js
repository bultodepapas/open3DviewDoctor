// Approved wording: every sentence about a structure, its tier, its state or a check.
// Sources: phrases.json, explanation-*.json, fidelity-report.json. Nothing is written here.

export class Wording {
  constructor({ phrases, explanations, report }) {
    this.phrases = phrases;
    this.explanations = explanations;
    this.report = report;
  }

  phrase(language, ...path) {
    return path.reduce((node, step) => node?.[step], this.phrases)?.[language] ?? '';
  }

  /** "tier" and "state" by code, in the approved words. */
  tier = (code, language) => this.phrase(language, 'tier', code);
  state = (code, language) => this.phrase(language, 'state', code);

  /** A section of the explanation for the current reader: 'summary', 'structure'... */
  section(mode, language, section, key = null) {
    const text = this.explanations[mode]?.segments.find(
      (s) => s.section === section && s.structure_key === key,
    );
    return text?.text[language] ?? '';
  }

  /** The label that must be shown when a model wrote the text. */
  aiLabel(mode, language) {
    return this.explanations[mode]?.ai_label?.[language] ?? '';
  }

  /** The notice, from the report; from the explanation when a run has no report. */
  notice(language) {
    return this.report?.[`notice_${language}`] ?? this.section('patient', language, 'notice');
  }
}

/** Three significant figures from 10 up, two below, as src/trasluz/explain/phrases.py does. */
export function formatNumber(value, language) {
  if (value === 0) return '0';
  const figures = Math.abs(value) >= 10 ? 3 : 2;
  const places = Math.max(0, figures - 1 - Math.floor(Math.log10(Math.abs(value))));
  const text = Number(value.toPrecision(figures)).toFixed(places);
  const short = text.includes('.') ? text.replace(/\.?0+$/, '') : text;
  return language === 'es' ? short.replace('.', ',') : short;
}
