import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { User, MapPin, Plus, Trash2, LogOut } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import addressApi from '../api/addresses';
import LoadingSpinner from '../components/common/LoadingSpinner';

const EMPTY_ADDR = {
  full_name: '', phone_number: '', street_line_1: '',
  city: '', state: '', postal_code: '', country: 'India', is_default: false,
};

const INPUT_CLS =
  'w-full px-3.5 py-2 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:border-blue-500 focus:bg-white focus:outline-none';

export default function UserProfile() {
  const { user, isAuthenticated, loading: authLoading, updateProfile, logout } = useAuth();
  const navigate = useNavigate();

  const [profile, setProfile] = useState({ first_name: '', last_name: '', phone_number: '', avatar_url: '' });
  const [addresses, setAddresses] = useState([]);
  const [showAddForm, setShowAddForm] = useState(false);
  const [newAddr, setNewAddr] = useState(EMPTY_ADDR);
  const [message, setMessage] = useState(null);
  const [saving, setSaving] = useState(false);

  const loadAddresses = () => {
    addressApi.getAddresses()
      .then((res) => setAddresses(Array.isArray(res) ? res : res.results || []))
      .catch(() => {});
  };

  useEffect(() => {
    if (user?.profile) {
      setProfile({
        first_name: user.profile.first_name || '',
        last_name: user.profile.last_name || '',
        phone_number: user.profile.phone_number || '',
        avatar_url: user.profile.avatar_url || '',
      });
    }
  }, [user]);

  useEffect(() => {
    if (isAuthenticated) loadAddresses();
  }, [isAuthenticated]);

  if (authLoading) return <LoadingSpinner message="Loading profile..." />;

  if (!isAuthenticated) {
    return (
      <div className="py-16 text-center space-y-4">
        <h2 className="text-2xl font-bold text-slate-900">Sign in to view your profile</h2>
        <button onClick={() => navigate('/login')} className="px-6 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold">
          Go to Login
        </button>
      </div>
    );
  }

  const handleProfileSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      await updateProfile(profile);
      setMessage('Profile updated!');
    } catch {
      setMessage('Failed to update profile.');
    } finally {
      setSaving(false);
    }
  };

  const handleAddAddress = async (e) => {
    e.preventDefault();
    try {
      await addressApi.createAddress({ ...newAddr, address_type: 'HOME' });
      setNewAddr(EMPTY_ADDR);
      setShowAddForm(false);
      loadAddresses();
    } catch {
      alert('Please check your address details.');
    }
  };

  const handleDeleteAddress = async (publicId) => {
    if (!window.confirm('Delete this address?')) return;
    await addressApi.deleteAddress(publicId);
    loadAddresses();
  };

  return (
    <div className="space-y-8 pb-16 max-w-5xl mx-auto">
      <div className="flex items-center justify-between border-b border-slate-200 pb-5">
        <div className="flex items-center gap-3">
          <div className="w-14 h-14 rounded-2xl bg-blue-600 text-white flex items-center justify-center font-bold text-xl">
            {(user?.profile?.first_name || user?.email || 'U')[0].toUpperCase()}
          </div>
          <div>
            <h1 className="text-2xl font-bold text-slate-900">{user?.profile?.full_name || user?.email}</h1>
            <p className="text-xs text-slate-500 font-mono">{user?.email} • {user?.role}</p>
          </div>
        </div>
        <button onClick={logout} className="inline-flex items-center gap-2 px-4 py-2 border border-rose-200 text-rose-600 rounded-xl text-xs font-semibold hover:bg-rose-50">
          <LogOut className="w-4 h-4" />
          <span>Sign Out</span>
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        <form onSubmit={handleProfileSave} className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <h2 className="font-bold text-slate-900 flex items-center gap-2">
            <User className="w-4 h-4 text-blue-600" />
            <span>Personal Info</span>
          </h2>
          {message && <p className="text-xs font-semibold text-emerald-700 bg-emerald-50 p-2 rounded-lg">{message}</p>}
          <input value={profile.first_name} onChange={(e) => setProfile({ ...profile, first_name: e.target.value })} placeholder="First Name" className={INPUT_CLS} />
          <input value={profile.last_name} onChange={(e) => setProfile({ ...profile, last_name: e.target.value })} placeholder="Last Name" className={INPUT_CLS} />
          <input value={profile.phone_number} onChange={(e) => setProfile({ ...profile, phone_number: e.target.value })} placeholder="Phone Number" className={INPUT_CLS} />
          <input type="url" value={profile.avatar_url} onChange={(e) => setProfile({ ...profile, avatar_url: e.target.value })} placeholder="Avatar URL (optional)" className={INPUT_CLS} />
          <button type="submit" disabled={saving} className="w-full py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold disabled:opacity-50">
            {saving ? 'Saving...' : 'Save Changes'}
          </button>
        </form>

        <div className="lg:col-span-2 bg-white rounded-3xl border border-slate-200 p-6 space-y-5">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-slate-900 flex items-center gap-2">
              <MapPin className="w-4 h-4 text-blue-600" />
              <span>Saved Addresses ({addresses.length})</span>
            </h2>
            <button onClick={() => setShowAddForm(!showAddForm)} className="inline-flex items-center gap-1 px-3 py-1.5 bg-blue-600 text-white rounded-lg text-xs font-semibold">
              <Plus className="w-3.5 h-3.5" />
              <span>{showAddForm ? 'Cancel' : 'Add Address'}</span>
            </button>
          </div>

          {showAddForm && (
            <form onSubmit={handleAddAddress} className="p-4 bg-slate-50 rounded-2xl border border-slate-200 grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input required value={newAddr.full_name} onChange={(e) => setNewAddr({ ...newAddr, full_name: e.target.value })} placeholder="Full Name" className={INPUT_CLS} />
              <input required value={newAddr.phone_number} onChange={(e) => setNewAddr({ ...newAddr, phone_number: e.target.value })} placeholder="Phone" className={INPUT_CLS} />
              <input required value={newAddr.street_line_1} onChange={(e) => setNewAddr({ ...newAddr, street_line_1: e.target.value })} placeholder="Street Address" className={`${INPUT_CLS} sm:col-span-2`} />
              <input required value={newAddr.city} onChange={(e) => setNewAddr({ ...newAddr, city: e.target.value })} placeholder="City" className={INPUT_CLS} />
              <input required value={newAddr.state} onChange={(e) => setNewAddr({ ...newAddr, state: e.target.value })} placeholder="State" className={INPUT_CLS} />
              <input required value={newAddr.postal_code} onChange={(e) => setNewAddr({ ...newAddr, postal_code: e.target.value })} placeholder="Postal Code" className={INPUT_CLS} />
              <label className="flex items-center gap-2 text-xs text-slate-700">
                <input type="checkbox" checked={newAddr.is_default} onChange={(e) => setNewAddr({ ...newAddr, is_default: e.target.checked })} />
                Set as default
              </label>
              <button type="submit" className="sm:col-span-2 py-2 bg-blue-600 text-white rounded-xl text-xs font-semibold">
                Save Address
              </button>
            </form>
          )}

          {addresses.length === 0 ? (
            <p className="text-sm text-slate-500">No saved addresses yet.</p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {addresses.map((addr) => (
                <div key={addr.public_id} className="p-4 rounded-2xl border border-slate-200 flex justify-between items-start gap-2">
                  <div className="text-xs space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-slate-900">{addr.full_name}</span>
                      {addr.is_default && <span className="text-[10px] font-semibold bg-blue-50 text-blue-600 px-2 py-0.5 rounded-full">Default</span>}
                    </div>
                    <p className="text-slate-600">{addr.street_line_1}</p>
                    <p className="text-slate-600">{addr.city}, {addr.state} - {addr.postal_code}</p>
                    <p className="text-slate-500">{addr.phone_number}</p>
                  </div>
                  <button onClick={() => handleDeleteAddress(addr.public_id)} className="p-1.5 text-slate-400 hover:text-rose-600">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
