import { I18nManager, Platform } from 'react-native';
import { create } from 'zustand';
import { getLanguage, saveLanguage } from '../services/secureStore';
import ur from './ur.json';
import urServer from './ur-server.json';

/**
 * Two languages, with the English sentence as the key: `t('Sign out')`, `t('{count} alerts', { count })`.
 *
 * A sentence without a translation is shown in English. `node scripts/check-translations.js` lists such sentences.
 * The <Text> and <HelperText> in `i18n/Text` and the shared form components translate what they are given, so only
 * accessibility labels and sentences with values in them need `t()` in a screen.
 */
export const LANGUAGES = [
  { code: 'en', name: 'English' },
  { code: 'ur', name: 'اردو' },
];

const isWeb = Platform.OS === 'web';

/** Turn the whole page or app around. A phone keeps this for its next start; until then the root view's direction does it. */
function applyDirection(language) {
  const rtl = language === 'ur';
  if (isWeb) {
    if (typeof document === 'undefined') return;
    document.documentElement.lang = language;
    document.documentElement.dir = rtl ? 'rtl' : 'ltr';
  } else {
    I18nManager.allowRTL(rtl);
    I18nManager.forceRTL(rtl);
  }
}

export const useLanguage = create((set) => ({
  language: 'en',

  /** The saved choice; on the web also `?lang=ur`, which the Urdu pages of the public site add to their links. */
  restore: async () => {
    const asked = isWeb ? new URLSearchParams(globalThis.location?.search ?? '').get('lang') : null;
    const language = [asked, await getLanguage()].find((code) => LANGUAGES.some((l) => l.code === code)) ?? 'en';
    if (asked === language) await saveLanguage(language);
    applyDirection(language);
    set({ language });
  },

  choose: async (language) => {
    await saveLanguage(language);
    applyDirection(language);
    set({ language });
  },
}));

export const isUrdu = () => useLanguage.getState().language === 'ur';

/**
 * True while the screen is Urdu but React Native's own left and right are not swapped: always on the web, and on a phone
 * until the app starts again. Paper's components place things by left and right, so they need help then.
 */
export const mirrored = () => isUrdu() && !I18nManager.isRTL;

/** Text that starts where the language starts. */
export const textStart = () => ({ textAlign: mirrored() ? 'right' : 'left', writingDirection: isUrdu() ? 'rtl' : 'ltr' });

/** For dates: Urdu month names with the digits used on plates and phones. */
export const dateLocale = () => (isUrdu() ? 'ur-PK-u-nu-latn' : undefined);

/** An arrow that points onwards: right in English, left in Urdu. */
export const forwardIcon = (name) => `${name}-${isUrdu() ? 'left' : 'right'}`;

const pattern = (key) => new RegExp(`^${key.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{(\w+)\}/g, '(?<$1>.+)')}$`);
const SERVER = Object.entries(urServer).map(([key, sentence]) => (key.includes('{') ? [pattern(key), sentence] : null)).filter(Boolean);

/** Messages that the API writes with values already in them, such as "Your vehicle LEA-1856 was seen". */
function fromServer(text) {
  if (urServer[text]) return urServer[text];
  for (const [regex, sentence] of SERVER) {
    const found = regex.exec(text);
    if (found) return fill(sentence, found.groups);
  }
  return text;
}

const URDU_LETTER = /[\u0600-\u06ff]/;
export const hasUrdu = (text) => URDU_LETTER.test(text);

/** Keep plates, times and English names in their own order inside an Urdu sentence (Unicode isolate marks). */
export const isolate = (text) => (isUrdu() && !hasUrdu(text) ? `\u2066${text}\u2069` : text);

const fill = (sentence, values) => sentence.replace(/\{(\w+)\}/g, (whole, name) => (values[name] == null ? whole : isolate(String(values[name]))));

export function t(text, values) {
  if (typeof text !== 'string') return text;
  const sentence = isUrdu() ? ur[text] ?? fromServer(text) : text;
  return values ? fill(sentence, values) : sentence;
}
