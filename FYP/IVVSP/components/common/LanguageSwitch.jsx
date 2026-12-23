import { Pressable, StyleSheet, View } from 'react-native';
import { Text } from 'react-native-paper';

import { LANGUAGES, useLanguage } from '../../i18n';
import { palette, radius, spacing } from '../../constants/colors';

/** English or Urdu. Each language is written in its own letters, so that everyone can find theirs. */
export default function LanguageSwitch({ onColour = false }) {
  const { language, choose } = useLanguage();
  return (
    <View style={styles.row} accessibilityRole="radiogroup">
      {LANGUAGES.map(({ code, name }) => {
        const chosen = code === language;
        return (
          <Pressable
            key={code}
            onPress={() => choose(code)}
            accessibilityRole="radio"
            accessibilityState={{ checked: chosen }}
            aria-checked={chosen}
            accessibilityLabel={name}
            hitSlop={6}
            style={[styles.option, { borderColor: onColour ? 'rgba(255,255,255,0.6)' : palette.slate300 },
              chosen && { backgroundColor: onColour ? palette.white : palette.blue100 }]}
            testID={`language-${code}`}
          >
            <Text style={[styles.name, { color: onColour && !chosen ? palette.white : palette.blue800 }]}>{name}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: spacing.sm },
  option: { borderWidth: 1, borderRadius: radius.md, paddingHorizontal: spacing.md, minHeight: 32, justifyContent: 'center' },
  name: { fontSize: 14, fontWeight: '700' },
});
