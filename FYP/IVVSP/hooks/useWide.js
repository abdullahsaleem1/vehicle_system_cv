import { useWindowDimensions } from 'react-native';

/** True on a computer or a large tablet: the tabs move to the side and pages get more room. */
export default function useWide() {
  return useWindowDimensions().width >= 900;
}
