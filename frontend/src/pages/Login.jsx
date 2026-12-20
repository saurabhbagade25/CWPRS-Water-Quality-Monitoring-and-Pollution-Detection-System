import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, Eye, EyeOff, ShieldCheck, Waves } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { apiPost } from "../api";

const googleClientId = import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim() || "";
let googleIdentityScriptPromise;

const loadGoogleIdentityServices = () => {
  if (window.google?.accounts?.id) return Promise.resolve(window.google.accounts.id);
  if (googleIdentityScriptPromise) return googleIdentityScriptPromise;

  googleIdentityScriptPromise = new Promise((resolve, reject) => {
    const scriptId = "google-identity-services";
    let script = document.getElementById(scriptId);
    let timeoutId;
    const cleanup = () => {
      window.clearTimeout(timeoutId);
      script?.removeEventListener("load", onLoad);
      script?.removeEventListener("error", onError);
    };
    const onLoad = () => {
      script.dataset.loaded = "true";
      cleanup();
      if (window.google?.accounts?.id) resolve(window.google.accounts.id);
      else reject(new Error("Google Identity Services loaded without its sign-in API."));
    };
    const onError = () => {
      cleanup();
      reject(new Error("Google sign-in could not load. Check your connection or content blockers."));
    };

    if (script?.dataset.loaded === "true" && !window.google?.accounts?.id) {
      reject(new Error("Google Identity Services did not initialize. Refresh the page and try again."));
      return;
    }

    if (!script) {
      script = document.createElement("script");
      script.id = scriptId;
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.defer = true;
    }
    script.addEventListener("load", onLoad, { once: true });
    script.addEventListener("error", onError, { once: true });
    timeoutId = window.setTimeout(() => {
      cleanup();
      reject(new Error("Google sign-in took too long to load. Please try again."));
    }, 12000);
    if (!script.isConnected) document.head.appendChild(script);
  }).catch((error) => {
    googleIdentityScriptPromise = null;
    throw error;
  });

  return googleIdentityScriptPromise;
};

const GoogleMark = () => (
  <svg aria-hidden="true" viewBox="0 0 48 48" className="google-mark">
    <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5Z" />
    <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.9c-.58 2.96-2.25 5.48-4.73 7.18l7.7 5.98c4.5-4.15 7.11-10.25 7.11-17.63Z" />
    <path fill="#FBBC05" d="M10.53 28.59a14.4 14.4 0 0 1 0-9.18l-7.98-6.2a23.99 23.99 0 0 0 0 21.58l7.98-6.2Z" />
    <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.9-5.82l-7.7-5.98c-2.14 1.44-4.88 2.3-8.2 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.2C6.51 42.62 14.62 48 24 48Z" />
  </svg>
);

const Login = () => {
  const navigate = useNavigate();
  const { login } = useAuth();
  const googleButtonRef = useRef(null);
  const credentialHandlerRef = useRef(null);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [providerError, setProviderError] = useState("");
  const [busy, setBusy] = useState(false);

  const completeLogin = (data) => {
    login(data.user, data.access_token);
    navigate("/dashboard", { replace: true });
  };

  const handleGoogleCredential = async (response) => {
    if (response?.error) {
      setProviderError(response.error_description || "Google sign-in was cancelled. Please try again.");
      return;
    }
    if (!response?.credential) {
      setProviderError("Google did not return a sign-in credential. Please try again.");
      return;
    }

    setError("");
    setProviderError("");
    setBusy(true);
    try {
      const data = await apiPost("/auth/google", { credential: response.credential }, false);
      completeLogin(data);
    } catch (err) {
      setProviderError(err.message || "Google sign-in could not be completed.");
    } finally {
      setBusy(false);
    }
  };
  credentialHandlerRef.current = handleGoogleCredential;

  useEffect(() => {
    if (!googleClientId || !googleButtonRef.current) return undefined;

    let cancelled = false;
    let resizeObserver;
    let renderedWidth = 0;

    const renderButton = () => {
      const google = window.google;
      const target = googleButtonRef.current;
      if (cancelled || !target || !google?.accounts?.id) return;
      const width = Math.max(220, Math.min(target.clientWidth || 360, 400));
      if (target.childElementCount && width === renderedWidth) return;
      target.replaceChildren();
      google.accounts.id.renderButton(target, {
        type: "standard",
        theme: "outline",
        size: "large",
        shape: "rectangular",
        text: "continue_with",
        width,
      });
      renderedWidth = width;
    };

    loadGoogleIdentityServices().then((identity) => {
      if (cancelled) return;
      identity.initialize({
        client_id: googleClientId,
        callback: (response) => credentialHandlerRef.current?.(response),
      });
      renderButton();
      if (window.ResizeObserver && googleButtonRef.current) {
        resizeObserver = new ResizeObserver(renderButton);
        resizeObserver.observe(googleButtonRef.current);
      }
    }).catch((cause) => {
      if (!cancelled) setProviderError(`${cause.message} You can still use your email and password.`);
    });

    return () => {
      cancelled = true;
      resizeObserver?.disconnect();
    };
  }, []);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setProviderError("");
    setBusy(true);
    try {
      const data = await apiPost("/auth/login", { email, password }, false);
      completeLogin(data);
    } catch (err) {
      setError(err.message || "Unable to sign in. Please check your details.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-page">
      <section className="auth-shell" aria-label="Sign in to CWPRS">
        <aside className="auth-showcase">
          <Link className="auth-brand" to="/dashboard" aria-label="CWPRS dashboard">
            <span className="auth-brand-mark"><Waves size={25} strokeWidth={2.4} /></span>
            <span>
              <strong>CWPRS</strong>
              <small>Water Quality System</small>
            </span>
          </Link>

          <div className="auth-showcase-copy">
            <span className="auth-eyebrow"><span /> FIELD INTELLIGENCE PLATFORM</span>
            <h1>Clear insight.<br /><span>Cleaner water.</span></h1>
            <p>Bring sensor readings, field locations, and sample imagery together in one monitoring workspace.</p>
          </div>

          <div className="auth-showcase-card" aria-label="Monitoring capabilities">
            <div className="auth-showcase-card-top">
              <span className="auth-live-dot" /> MONITORING WORKSPACE
              <span className="auth-card-wave"><Waves size={17} /></span>
            </div>
            <div className="auth-sparkline" aria-hidden="true">
              <span /><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /><span />
            </div>
            <div className="auth-showcase-card-bottom">
              <span>Sensor trends</span>
              <span>Location history</span>
              <span>ML analysis</span>
            </div>
          </div>

          <p className="auth-showcase-footer"><ShieldCheck size={15} /> Secure access to your monitoring workspace</p>
        </aside>

        <div className="auth-panel">
          <div className="auth-panel-heading">
            <span className="auth-mobile-brand"><Waves size={23} /> CWPRS</span>
            <p className="auth-eyebrow">WELCOME BACK</p>
            <h2>Sign in to your account</h2>
            <p className="auth-subtitle">Continue to your water quality dashboard.</p>
          </div>

          {error && <div className="form-error" role="alert">{error}</div>}

          {googleClientId ? (
            <div className={`google-button-slot${busy ? " is-busy" : ""}`} ref={googleButtonRef} aria-label="Continue with Google" />
          ) : (
            <button type="button" className="google-fallback-button" disabled aria-describedby="google-config-hint">
              <GoogleMark />
              <span>Google sign-in setup required</span>
            </button>
          )}

          {providerError && <div className="form-error provider-error" role="alert">{providerError}</div>}
          {!googleClientId && <p className="auth-config-hint" id="google-config-hint">Add the same Google OAuth Web client ID to <code>frontend/.env.local</code> and <code>backend/.env</code>, then restart both servers.</p>}

          <div className="auth-divider"><span>or sign in with email</span></div>

          <form className="auth-form" onSubmit={handleSubmit}>
            <div className="form-group">
              <label htmlFor="email">Email address</label>
              <input
                id="email"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="username"
                required
              />
            </div>

            <div className="form-group">
              <div className="auth-label-row">
                <label htmlFor="password">Password</label>
              </div>
              <div className="password-input-wrap">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  placeholder="Enter your password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                />
                <button type="button" className="password-visibility" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? "Hide password" : "Show password"}>
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            <button type="submit" className="auth-button" disabled={busy}>
              <span>{busy ? "Signing in..." : "Sign in"}</span>
              {!busy && <ArrowRight size={18} />}
            </button>
          </form>

          <p className="auth-switch">New to CWPRS? <Link to="/register">Create an account</Link></p>
          <Link className="auth-dashboard-link" to="/dashboard">Explore the dashboard without signing in</Link>
          <p className="auth-legal">By continuing, you agree to use this system for authorized water-quality monitoring.</p>
        </div>
      </section>
    </main>
  );
};

export default Login;
