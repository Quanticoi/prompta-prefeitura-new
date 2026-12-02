import React from "react";
import { QRCodeSVG } from "qrcode.react";

export function AuthenticatorSetup({
  email,
  secret,
}: {
  email: string;
  secret: string;
}) {
  const params = new URLSearchParams({
    secret,
    issuer: "Prompta",
    algorithm: "SHA1",
    digits: "6",
    period: "30",
  });
  return (
    <div className="access-key">
      <b>Vincular Google Authenticator</b>
      <p>
        No celular, toque em <strong>+</strong>, escolha ler um QR Code e aponte
        a câmera para este código.
      </p>
      <QRCodeSVG
        value={`otpauth://totp/Prompta:${encodeURIComponent(email)}?${params}`}
        size={176}
        marginSize={4}
        role="img"
        title="QR Code para vincular esta conta ao autenticador"
      />
      <details>
        <summary>Inserir a chave manualmente</summary>
        <code>{secret}</code>
      </details>
    </div>
  );
}
