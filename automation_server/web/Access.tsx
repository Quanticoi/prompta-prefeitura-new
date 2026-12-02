import React, { useEffect, useRef, useState } from "react";
import "@fontsource/instrument-serif/latin-400.css";
import "@fontsource/instrument-serif/latin-400-italic.css";
import "@fontsource-variable/dm-sans/wght.css";
import "./access.css";
import { AuthenticatorSetup } from "./AuthenticatorSetup";

type Call = <T>(path: string, method?: string, body?: unknown) => Promise<T>;
const guide = [
  ["Monitoramento", "Acompanhe as edições dos seus diários."],
  ["Curadoria", "Revise as pautas antes da publicação."],
  ["Pesquisa", "Encontre boletins e consulte as fontes."],
];
export function Access({
  api,
  onAuthenticated,
}: {
  api: Call;
  onAuthenticated: () => Promise<void>;
}) {
  const path = location.pathname.replace(/\/$/, "");
  const activationPage = path === "/primeiro-acesso";
  const [token] = useState(() => {
    const fragment = location.hash.slice(1);
    return activationPage && /^[A-Za-z0-9_-]{40,128}$/.test(fragment)
      ? fragment
      : "";
  });
  const signup = activationPage && Boolean(token);
  const home = path !== "/login" && !activationPage;
  const [invite, setInvite] = useState<{ email: string; key: string } | null>(
    null,
  );
  const [email, setEmail] = useState(""),
    [password, setPassword] = useState(""),
    [name, setName] = useState(""),
    [code, setCode] = useState("");
  const [mfa, setMfa] = useState(false),
    [visible, setVisible] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const otpInput = useRef<HTMLInputElement>(null);
  const [help, setHelp] = useState(location.hash === "#ajuda");
  useEffect(() => {
    if (!activationPage) return;
    window.history.replaceState(
      null,
      "",
      token ? "/primeiro-acesso" : "/login",
    );
    if (!token) return;
    let active = true;
    api<{ email: string; key: string }>("/first-access", "POST", { token })
      .then((data) => {
        if (active) setInvite(data);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [activationPage, token]);
  useEffect(() => {
    if (mfa) otpInput.current?.focus();
  }, [mfa]);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (signup) {
        await api("/first-access/complete", "POST", {
          token,
          name,
          password,
          code,
        });
      } else {
        const result = await api<{ next?: string }>("/session", "POST", {
          email,
          password,
          ...(mfa ? { code } : {}),
        });
        if (result.next === "authenticator") {
          setMfa(true);
          return;
        }
      }
      setPassword("");
      setCode("");
      history.replaceState(null, "", "/");
      await onAuthenticated();
    } catch (err) {
      setError(
        mfa && err instanceof Error && err.message === "Credenciais inválidas"
          ? "O código é inválido ou já foi usado. Informe o código atual do aplicativo."
          : (err as Error).message,
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="access">
      <header className="access-head">
        <a className="access-brand" href="/" aria-label="Prompta, início">
          <span className="access-mark" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          Prompta<span className="brand-dot">.</span>
        </a>
        <span className="access-divider" aria-hidden="true" />
        <span className="access-descriptor">Inteligência editorial</span>
        <a className="access-nav" href={home ? "/login#ajuda" : "/"}>
          {home ? "Ajuda de acesso" : "Voltar ao início"}{" "}
          <span aria-hidden="true">{home ? "↗" : "↖"}</span>
        </a>
      </header>
      <main className={"access-main " + (home ? "is-home" : "is-auth")}>
        <div className="access-copy">
          {home ? (
            <>
              <p className="access-kicker">Diários oficiais</p>
              <h1>
                O poder público,
                <br />
                <em>em perspectiva.</em>
              </h1>
              <p className="access-intro">
                Acompanhe as publicações oficiais, revise as pautas da sua
                equipe e consulte as fontes de cada boletim.
              </p>
              <a className="access-cta" href="/login">
                Entrar na plataforma <span aria-hidden="true">↗</span>
              </a>
            </>
          ) : (
            <>
              <p className="access-kicker">
                {signup ? "Primeiro acesso" : "Área da equipe"}
              </p>
              <h1>
                {signup
                  ? invite
                    ? "Ative sua conta."
                    : "Ativação da conta"
                  : mfa
                    ? "Confirme o acesso."
                    : "Entre na sua conta."}
              </h1>
              {(!signup || invite) && (
                <p className="access-intro">
                  {signup
                    ? "Escolha sua senha e configure no celular o código que você usará para entrar."
                    : mfa
                      ? "No celular, abra o aplicativo que você vinculou à conta, como o Google Authenticator. Digite os seis dígitos que aparecem em Prompta."
                      : "Use o e-mail e a senha cadastrados para você no Prompta."}
                </p>
              )}
              {(!signup || invite) && (
                <form onSubmit={submit} className="access-form">
                  {(!mfa || signup) && (
                    <>
                      <label>
                        E-mail
                        <input
                          type="email"
                          autoComplete="username"
                          value={invite?.email ?? email}
                          onChange={(e) => setEmail(e.target.value)}
                          readOnly={signup}
                          required
                          placeholder="voce@empresa.com.br"
                        />
                      </label>
                      {signup && (
                        <label>
                          Seu nome
                          <input
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            autoComplete="name"
                            required
                            maxLength={160}
                          />
                        </label>
                      )}
                      <div className="access-password-field">
                        <label htmlFor="access-password">
                          {signup ? "Crie uma senha" : "Senha"}
                        </label>
                        <span className="access-password">
                          <input
                            id="access-password"
                            type={visible ? "text" : "password"}
                            autoComplete={
                              signup ? "new-password" : "current-password"
                            }
                            minLength={signup ? 12 : 1}
                            maxLength={256}
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            required
                            aria-describedby={
                              signup ? "password-hint" : undefined
                            }
                          />
                          <button
                            type="button"
                            aria-label={
                              visible ? "Ocultar senha" : "Mostrar senha"
                            }
                            onClick={() => setVisible(!visible)}
                          >
                            {visible ? "Ocultar" : "Mostrar"}
                          </button>
                        </span>
                      </div>
                      {signup && (
                        <small id="password-hint">
                          Use pelo menos 12 caracteres.
                        </small>
                      )}
                    </>
                  )}
                  {invite && (
                    <AuthenticatorSetup
                      email={invite.email}
                      secret={invite.key}
                    />
                  )}
                  {(mfa || signup) && (
                    <label>
                      Código do autenticador
                      <input
                        ref={otpInput}
                        type="text"
                        autoComplete="one-time-code"
                        inputMode="numeric"
                        pattern="[0-9]{6}"
                        minLength={6}
                        maxLength={6}
                        value={code}
                        onChange={(e) => setCode(e.target.value)}
                        required
                        placeholder="000000"
                      />
                    </label>
                  )}
                  {error && (
                    <p className="access-error" role="alert">
                      {error}
                    </p>
                  )}
                  <button className="access-cta" disabled={busy}>
                    {busy
                      ? "Aguarde…"
                      : signup
                        ? "Ativar e entrar"
                        : mfa
                          ? "Confirmar código"
                          : "Entrar"}{" "}
                    <span aria-hidden="true">→</span>
                  </button>
                  {mfa && (
                    <button
                      type="button"
                      className="access-textbutton"
                      onClick={() => {
                        setMfa(false);
                        setPassword("");
                        setCode("");
                        setError("");
                      }}
                    >
                      Usar outra conta
                    </button>
                  )}
                </form>
              )}
              {signup && !invite && (
                <p role={error ? "alert" : "status"}>
                  {error || "Verificando o primeiro acesso…"}
                </p>
              )}
              {!signup && (
                <details
                  className="access-help"
                  open={help}
                  onToggle={(e) => setHelp(e.currentTarget.open)}
                >
                  <summary>Preciso de ajuda para entrar</summary>
                  <p>
                    Para solicitar acesso ou recuperar sua senha, fale com o
                    administrador da sua equipe.
                  </p>
                </details>
              )}
            </>
          )}
        </div>
        <div className="access-photo">
          <img
            src="/arquitetura.jpg"
            alt="Colunas modernistas iluminadas pelo sol junto a um espelho d’água"
            fetchPriority="high"
          />
        </div>
      </main>
      {home && (
        <div className="access-guide" aria-label="Recursos da plataforma">
          {guide.map(([title, description], i) => (
            <div className="access-feature" key={title}>
              <span
                className={"feature-symbol feature-" + i}
                aria-hidden="true"
              />
              <div>
                <h2>{title}</h2>
                <p>{description}</p>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
