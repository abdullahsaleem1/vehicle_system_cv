import useAuthStore from '../store/authStore';
import useDataStore from '../store/dataStore';
import { maskCnic, maskPhone, maskName } from '../utils/format';

// Field-level anonymization (FR-07 / NFR-24): applied for everyone except the super admin, and in every export.
export const usePrivacy = () => {
  const user = useAuthStore((s) => s.user);
  const an = useDataStore((s) => s.settings.anonymization);
  const on = (flag, forceAll) => flag && (forceAll || user?.role !== 'super_admin');
  return {
    cnic: (v, forceAll) => (on(an.cnic, forceAll) ? maskCnic(v) : v),
    phone: (v, forceAll) => (on(an.phone, forceAll) ? maskPhone(v) : v),
    name: (v, forceAll) => (on(an.citizenName, forceAll) ? maskName(v) : v),
  };
};
