import { useEffect, useState } from "react";
import { Activity, CalendarDays, Database, Fingerprint, Mail, ShieldCheck, UserRound } from "lucide-react";
import { apiGet } from "../api";
import { useAuth } from "../context/AuthContext";

const displayRole = (role) => {
  if (!role) return "Operator";
  return role.toLowerCase().split(/[_\s-]+/).map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(" ");
};

const dateLabel = (value) => {
  if (!value) return "Not provided";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Not provided"
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
};

const Profile = () => {
  const { user, isAuthenticated } = useAuth();
  const [profile, setProfile] = useState(user);

  useEffect(() => {
    let active = true;
    setProfile(user);
    if (isAuthenticated) {
      apiGet("/auth/me").then((data) => { if (active) setProfile(data); }).catch(() => {});
    }
    return () => { active = false; };
  }, [user, isAuthenticated]);

  const name = profile?.name || "Guest preview";
  const email = profile?.email || "No email linked";
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0].toUpperCase()).join("") || "CW";
  const role = profile?.role ? displayRole(profile.role) : isAuthenticated ? "Operator" : "Guest";
  const accountId = profile?.id != null ? String(profile.id) : "Guest session";

  return (
    <div className="profile-page">
      <div className="page-header">
        <div>
          <h1>My Profile</h1>
          <p>Account identity and access details for the CWPRS monitoring workspace.</p>
        </div>
      </div>

      <section className="profile-hero" aria-label="Account summary">
        <div className="profile-avatar" aria-hidden="true">{initials}</div>
        <div className="profile-hero-copy">
          <p className="profile-eyebrow">CWPRS monitoring account</p>
          <h2>{name}</h2>
          <p className="profile-email"><Mail size={16} /> {email}</p>
          <div className="profile-badges">
            <span className="profile-role"><ShieldCheck size={15} /> {role}</span>
            <span className={`profile-session-badge ${isAuthenticated ? "is-active" : "is-guest"}`}>
              <span className="profile-session-dot" /> {isAuthenticated ? "Signed in" : "Guest preview"}
            </span>
          </div>
        </div>
        <div className="profile-account-id">
          <span>Account ID</span>
          <strong>{accountId}</strong>
        </div>
      </section>

      <div className="profile-detail-grid">
        <section className="profile-card profile-detail-card">
          <div className="profile-card-header">
            <UserRound size={19} />
            <div>
              <h2>Account details</h2>
              <p>Information associated with this account.</p>
            </div>
          </div>
          <dl className="profile-detail-list">
            <div className="profile-detail-row">
              <dt><UserRound size={16} /> Full name</dt>
              <dd>{name}</dd>
            </div>
            <div className="profile-detail-row">
              <dt><Mail size={16} /> Email address</dt>
              <dd>{email}</dd>
            </div>
            <div className="profile-detail-row">
              <dt><Fingerprint size={16} /> User number</dt>
              <dd>{profile?.id ?? "Not assigned"}</dd>
            </div>
            <div className="profile-detail-row">
              <dt><CalendarDays size={16} /> Member since</dt>
              <dd>{dateLabel(profile?.created_at || profile?.createdAt)}</dd>
            </div>
          </dl>
        </section>

        <section className="profile-card profile-detail-card">
          <div className="profile-card-header">
            <ShieldCheck size={19} />
            <div>
              <h2>Access & workspace</h2>
              <p>Your current sign-in and monitoring access.</p>
            </div>
          </div>
          <div className="profile-access-list">
            <div className="profile-access-item">
              <span className="profile-access-icon"><Activity size={18} /></span>
              <div><span>Session</span><strong>{isAuthenticated ? "Authenticated account" : "Read-only preview"}</strong></div>
            </div>
            <div className="profile-access-item">
              <span className="profile-access-icon"><ShieldCheck size={18} /></span>
              <div><span>Access role</span><strong>{role}</strong></div>
            </div>
            <div className="profile-access-item">
              <span className="profile-access-icon"><Database size={18} /></span>
              <div><span>Workspace</span><strong>Water Quality Monitoring</strong></div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};

export default Profile;
