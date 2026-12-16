import { create } from 'zustand';

// small UI state: the slide-in navigation drawer on phones and tablets
const useUiStore = create((set) => ({
  navOpen: false,
  setNavOpen: (navOpen) => set({ navOpen }),
}));
export default useUiStore;
