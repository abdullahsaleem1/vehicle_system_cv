import { Children } from 'react';
import { HelperText as PaperHelperText, Text as PaperText } from 'react-native-paper';
import { hasUrdu, isUrdu, t, textStart } from './index';

/** Translate the sentences among the children and keep the spaces around them. */
function translated(children) {
  if (!isUrdu()) return children;
  return Children.map(children, (child) => {
    if (typeof child !== 'string') return child;
    const sentence = child.trim();
    return sentence ? child.replace(sentence, () => t(sentence)) : child;
  });
}

/** Names, plates and what people wrote in English read from left to right, though they still stand on the right. */
const direction = (children) => {
  const parts = Children.toArray(children);
  const english = parts.length > 0 && parts.every((part) => typeof part !== 'object') && !hasUrdu(parts.join(''));
  return english ? { writingDirection: 'ltr' } : null;
};

/** Urdu letters join, so extra space between letters breaks words apart, and they need taller lines. */
const JOINED = { letterSpacing: 0, lineHeight: undefined };

export function Text({ children, style, ...props }) {
  const content = translated(children);
  return (
    <PaperText {...props} style={isUrdu() ? [textStart(), style, JOINED, direction(content)] : style}>
      {content}
    </PaperText>
  );
}

export function HelperText({ children, style, ...props }) {
  return (
    <PaperHelperText {...props} style={[isUrdu() && textStart(), style]}>
      {translated(children)}
    </PaperHelperText>
  );
}
