// Same rule as evals/luculent_metrics.py `language`; evals/fixtures/luculent-language.json keeps them equal.
const OMIT = [/```[\s\S]*?```/g, /`[^`]*`/g, /https?:\/\/\S+/g, /<[^>]+>/g];
const HANGUL = /[가-힣]/g;
const LATIN = /[A-Za-z]/g;

function language(text, minimum = 40) {
  let rest = text;
  for (const pattern of OMIT) rest = rest.replace(pattern, '');
  const korean = (rest.match(HANGUL) ?? []).length;
  const total = korean + (rest.match(LATIN) ?? []).length;
  if (total < minimum) return null;
  return korean / total < 0.15 ? 'en' : 'ko';
}

module.exports = { language };
