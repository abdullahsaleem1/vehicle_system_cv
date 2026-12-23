import { View } from 'react-native';
import { SegmentedButtons } from 'react-native-paper';
import { mirrored } from '../../i18n';

/** Paper rounds the first button on the left and the last on the right, so in Urdu they are put in reverse from left to right. */
export default function Segments({ buttons, style, ...props }) {
  const turn = mirrored();
  return (
    <View dir={turn ? 'ltr' : undefined} style={[style, turn && { direction: 'ltr' }]}>
      <SegmentedButtons {...props} buttons={turn ? [...buttons].reverse() : buttons} />
    </View>
  );
}
