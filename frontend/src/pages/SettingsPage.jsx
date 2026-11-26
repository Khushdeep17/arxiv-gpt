import React, { useState, useEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  User,
  Shield,
  Trash2,
  ArrowLeft,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Eye,
  EyeOff,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import {
  fetchCurrentUser,
  updateProfile,
  changePassword,
  deleteAccount,
  formatApiError,
} from "../services/api";

export default function SettingsPage() {
  const { user, isAuthenticated, loading: authLoading, logout, updateUserData } = useAuth();
  const navigate = useNavigate();

  // Profile Form state
  const [fullName, setFullName] = useState("");
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState("");
  const [profileError, setProfileError] = useState("");

  // Password Form state
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showOldPassword, setShowOldPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordSuccess, setPasswordSuccess] = useState("");
  const [passwordError, setPasswordError] = useState("");

  // Delete modal state
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  useEffect(() => {
    if (authLoading) return;
    if (!isAuthenticated) {
      navigate("/login");
      return;
    }

    if (user) {
      setFullName(user.full_name || "");
    }

    fetchCurrentUser()
      .then((res) => {
        const data = res.data;
        if (data) {
          setFullName(data.full_name || "");
        }
      })
      .catch(() => {});
  }, [isAuthenticated, authLoading, user, navigate]);

  const handleUpdateProfile = async (e) => {
    e.preventDefault();
    setProfileSaving(true);
    setProfileSuccess("");
    setProfileError("");

    try {
      const res = await updateProfile({
        full_name: fullName,
      });

      if (updateUserData) {
        updateUserData(res.data);
      }
      setProfileSuccess("Profile updated successfully!");
    } catch (err) {
      setProfileError(formatApiError(err, "Failed to update profile."));
    } finally {
      setProfileSaving(false);
    }
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setPasswordSaving(true);
    setPasswordSuccess("");
    setPasswordError("");

    if (newPassword !== confirmPassword) {
      setPasswordError("New passwords do not match.");
      setPasswordSaving(false);
      return;
    }

    if (newPassword.length < 8) {
      setPasswordError("New password must be at least 8 characters long.");
      setPasswordSaving(false);
      return;
    }

    try {
      await changePassword({
        old_password: oldPassword,
        new_password: newPassword,
      });

      setPasswordSuccess("Password updated successfully! Logging you out to re-authenticate...");
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");

      // Auto-logout after password change to expire previous session
      setTimeout(async () => {
        await logout();
        navigate("/login");
      }, 1500);
    } catch (err) {
      setPasswordError(formatApiError(err, "Failed to change password."));
      setPasswordSaving(false);
    }
  };

  const handleDeleteAccount = async () => {
    if (deleteConfirmText !== "DELETE") {
      setDeleteError("Please type DELETE exactly to confirm.");
      return;
    }

    setDeleting(true);
    setDeleteError("");

    try {
      await deleteAccount();
      await logout();
      navigate("/");
    } catch (err) {
      setDeleteError(formatApiError(err));
      setDeleting(false);
    }
  };

  const userInitials = (fullName || user?.full_name || user?.email || "U")
    .substring(0, 2)
    .toUpperCase();

  useEffect(() => {
    if (!showDeleteModal) return undefined;
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setShowDeleteModal(false);
        setDeleteConfirmText("");
        setDeleteError("");
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [showDeleteModal]);

  if (authLoading) {
    return (
      <div className="min-h-screen bg-dark-canvas flex items-center justify-center">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-500" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-dark-canvas text-dark-primary flex flex-col font-sans">
      {/* Top Navigation */}
      <header className="border-b border-dark-border-subtle bg-dark-sidebar/90 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <Link
            to="/workspace"
            className="flex items-center gap-2 text-sm text-dark-secondary hover:text-indigo-400 transition-colors rounded-lg px-2 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Back to Workspace</span>
          </Link>

          <div className="flex items-center gap-2">
            <span className="text-xs bg-indigo-950/60 border border-indigo-500/30 text-indigo-300 px-3 py-1 rounded-full font-medium">
              Account Settings
            </span>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-3xl w-full mx-auto px-4 sm:px-6 py-8 space-y-8">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-dark-primary flex items-center gap-2.5">
            <User className="w-6 h-6 text-indigo-400" />
            Account & Security Settings
          </h1>
          <p className="text-xs text-dark-secondary mt-1">
            Manage your display name and account password credentials.
          </p>
        </div>

        {/* Section 1: Profile Information */}
        <section className="bg-dark-card border border-dark-border rounded-2xl p-6 shadow-xl space-y-6">
          <div className="border-b border-dark-border-subtle pb-4 flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-dark-primary">Profile Information</h2>
              <p className="text-xs text-dark-secondary">Update your display name.</p>
            </div>
            <div className="w-11 h-11 rounded-xl bg-gradient-to-tr from-indigo-600 to-violet-600 flex items-center justify-center text-white text-sm font-bold shadow-md shrink-0">
              {userInitials}
            </div>
          </div>

          {profileSuccess && (
            <div className="flex items-center gap-2 p-3 bg-emerald-950/40 border border-emerald-500/30 rounded-xl text-emerald-300 text-xs">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{profileSuccess}</span>
            </div>
          )}

          {profileError && (
            <div className="flex items-center gap-2 p-3 bg-rose-950/40 border border-rose-500/30 rounded-xl text-rose-300 text-xs">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{profileError}</span>
            </div>
          )}

          <form onSubmit={handleUpdateProfile} className="space-y-6">

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="settings-email" className="block text-xs font-medium text-dark-secondary mb-1.5">Email Address</label>
                <input
                  id="settings-email"
                  type="email"
                  disabled
                  value={user?.email || ""}
                  className="w-full bg-dark-inset/60 border border-dark-border rounded-xl px-3.5 py-2.5 text-xs text-dark-muted cursor-not-allowed"
                />
              </div>

              <div>
                <label htmlFor="settings-fullname" className="block text-xs font-medium text-dark-secondary mb-1.5">Full Name</label>
                <input
                  id="settings-fullname"
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Khushdeep Singh"
                  className="w-full bg-dark-inset border border-dark-border rounded-xl px-3.5 py-2.5 text-xs text-dark-primary focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500"
                />
              </div>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={profileSaving}
                className="px-5 py-2 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold rounded-xl transition-colors flex items-center gap-2 shadow-lg shadow-indigo-600/20 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
              >
                {profileSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Save Changes
              </button>
            </div>
          </form>
        </section>

        {/* Section 2: Security & Password with Visibility Toggles */}
        <section className="bg-dark-card border border-dark-border rounded-2xl p-6 shadow-xl space-y-6">
          <div className="border-b border-dark-border-subtle pb-4">
            <h2 className="text-base font-semibold text-dark-primary flex items-center gap-2">
              <Shield className="w-4 h-4 text-indigo-400" />
              Security & Password
            </h2>
            <p className="text-xs text-slate-400">
              Update your account password. Once changed, you will be automatically logged out.
            </p>
          </div>

          {passwordSuccess && (
            <div className="flex items-center gap-2 p-3 bg-emerald-950/40 border border-emerald-500/30 rounded-xl text-emerald-300 text-xs">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{passwordSuccess}</span>
            </div>
          )}

          {passwordError && (
            <div className="flex items-center gap-2 p-3 bg-rose-950/40 border border-rose-500/30 rounded-xl text-rose-300 text-xs">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{passwordError}</span>
            </div>
          )}

          <form onSubmit={handleChangePassword} className="space-y-4">
            <div>
              <label htmlFor="settings-old-password" className="block text-xs font-medium text-dark-secondary mb-1.5">Current Password</label>
              <div className="relative">
                <input
                  id="settings-old-password"
                  type={showOldPassword ? "text" : "password"}
                  required
                  value={oldPassword}
                  onChange={(e) => setOldPassword(e.target.value)}
                  className="w-full bg-dark-inset border border-dark-border rounded-xl pl-3.5 pr-11 py-2.5 text-xs text-dark-primary focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500"
                />
                <button
                  type="button"
                  onClick={() => setShowOldPassword(!showOldPassword)}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 min-h-[32px] min-w-[32px] flex items-center justify-center rounded-lg text-dark-muted hover:text-dark-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                  aria-label={showOldPassword ? "Hide password" : "Show password"}
                >
                  {showOldPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="settings-new-password" className="block text-xs font-medium text-dark-secondary mb-1.5">New Password</label>
                <div className="relative">
                  <input
                    id="settings-new-password"
                    type={showNewPassword ? "text" : "password"}
                    required
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Min. 8 characters"
                    className="w-full bg-dark-inset border border-dark-border rounded-xl pl-3.5 pr-11 py-2.5 text-xs text-dark-primary focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500"
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword(!showNewPassword)}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 min-h-[32px] min-w-[32px] flex items-center justify-center rounded-lg text-dark-muted hover:text-dark-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                    aria-label={showNewPassword ? "Hide password" : "Show password"}
                  >
                    {showNewPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label htmlFor="settings-confirm-password" className="block text-xs font-medium text-dark-secondary mb-1.5">Confirm New Password</label>
                <div className="relative">
                  <input
                    id="settings-confirm-password"
                    type={showConfirmPassword ? "text" : "password"}
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="w-full bg-dark-inset border border-dark-border rounded-xl pl-3.5 pr-11 py-2.5 text-xs text-dark-primary focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 min-h-[32px] min-w-[32px] flex items-center justify-center rounded-lg text-dark-muted hover:text-dark-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                    aria-label={showConfirmPassword ? "Hide password" : "Show password"}
                  >
                    {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <button
                type="submit"
                disabled={passwordSaving}
                className="px-5 py-2 bg-dark-inset hover:bg-dark-subtle border border-dark-border disabled:opacity-50 text-dark-primary text-xs font-semibold rounded-xl transition-colors flex items-center gap-2 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              >
                {passwordSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Change Password & Sign Out
              </button>
            </div>
          </form>
        </section>

        {/* Section 3: Danger Zone (Account Deletion) */}
        <section className="bg-rose-950/10 border border-rose-900/30 rounded-2xl p-6 space-y-4">
          <div>
            <h2 className="text-base font-semibold text-rose-300 flex items-center gap-2">
              <Trash2 className="w-4 h-4 text-rose-400" />
              Danger Zone
            </h2>
            <p className="text-xs text-rose-200/70 mt-1">
              Permanently delete your account and all associated research sessions, history, and bookmarks.
            </p>
          </div>

          <div className="flex justify-start">
            <button
              type="button"
              onClick={() => setShowDeleteModal(true)}
              className="px-4 py-2 bg-rose-600/20 hover:bg-rose-600 border border-rose-500/40 text-rose-300 hover:text-white text-xs font-semibold rounded-xl transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500"
            >
              Delete Account
            </button>
          </div>
        </section>
      </main>

      {/* Delete Confirmation Modal */}
      {showDeleteModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-modal-title"
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
        >
          <div className="bg-dark-card border border-rose-500/30 rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="w-12 h-12 rounded-xl bg-rose-500/10 border border-rose-500/20 flex items-center justify-center text-rose-400 mx-auto">
              <AlertCircle className="w-6 h-6" />
            </div>

            <div className="text-center">
              <h3 id="delete-modal-title" className="text-base font-bold text-dark-primary">Delete Account Permanently?</h3>
              <p className="text-xs text-dark-secondary mt-1">
                This action cannot be undone. All your query records and saved paper associations will be erased immediately.
              </p>
            </div>

            {deleteError && (
              <div className="p-3 bg-rose-950/60 border border-rose-500/40 rounded-xl text-rose-300 text-xs">
                {deleteError}
              </div>
            )}

            <div>
              <label htmlFor="settings-delete-confirm" className="block text-xs font-medium text-dark-secondary mb-1">
                Type <span className="font-mono text-rose-400 font-bold">DELETE</span> to confirm:
              </label>
              <input
                id="settings-delete-confirm"
                type="text"
                value={deleteConfirmText}
                onChange={(e) => setDeleteConfirmText(e.target.value)}
                placeholder="DELETE"
                className="w-full bg-dark-inset border border-dark-border rounded-xl px-3.5 py-2 text-xs text-dark-primary focus:outline-none focus:border-rose-500 focus:ring-2 focus:ring-rose-500 font-mono"
              />
            </div>

            <div className="flex items-center gap-3 pt-2">
              <button
                type="button"
                onClick={() => {
                  setShowDeleteModal(false);
                  setDeleteConfirmText("");
                  setDeleteError("");
                }}
                className="flex-1 py-2 bg-dark-inset hover:bg-dark-subtle text-dark-secondary text-xs font-semibold rounded-xl transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleDeleteAccount}
                disabled={deleting || deleteConfirmText !== "DELETE"}
                className="flex-1 py-2 bg-rose-600 hover:bg-rose-500 disabled:opacity-40 text-white text-xs font-semibold rounded-xl transition-colors flex items-center justify-center gap-2 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400"
              >
                {deleting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Confirm Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
