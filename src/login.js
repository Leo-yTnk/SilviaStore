import { installFolds, setBusy } from "./motion.mjs";

installFolds();

const login = document.getElementById("login-form");
const verify = document.getElementById("verify-form");
const enroll = document.getElementById("enroll");
const restart = document.getElementById("restart");
const status = document.getElementById("login-status");
let factorId;
let busy = false;

async function action(endpoint, body, onSuccess) {
  if (busy) return;
  busy = true;
  const controls = document.querySelectorAll("button");
  controls.forEach(button => { button.disabled = true; });
  setBusy(status, "Aguarde.", true);
  try {
    const response = await fetch("/api/auth/" + endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    status.textContent = "";
    onSuccess(result);
  } catch (error) {
    status.textContent = error instanceof TypeError ? "Falha de conexão. Tente novamente." : error.message;
  } finally {
    busy = false;
    controls.forEach(button => { button.disabled = false; });
  }
}

function showVerification(id) {
  factorId = id;
  verify.hidden = false;
  verify.elements.code.focus();
}

login.addEventListener("submit", event => {
  event.preventDefault();
  const { email, password } = Object.fromEntries(new FormData(login));
  login.elements.password.value = "";
  action("login", { email, password }, result => {
    login.hidden = true;
    restart.hidden = false;
    if (result.factorId) showVerification(result.factorId);
    else {
      enroll.hidden = false;
      status.textContent = "No primeiro acesso, configure seu aplicativo autenticador.";
    }
  });
});

enroll.addEventListener("click", () => {
  action("enroll", {}, result => {
    enroll.hidden = true;
    document.getElementById("setup").hidden = false;
    document.getElementById("setup-key").textContent = result.secret;
    const qrCode = document.getElementById("qr-code");
    const showManualSetup = () => {
      qrCode.hidden = true;
      document.querySelector("#setup details").open = true;
      document.getElementById("setup-instructions").textContent = "Use a chave abaixo para configurar seu aplicativo autenticador.";
    };
    if (result.qr) {
      qrCode.addEventListener("error", showManualSetup, { once: true });
      qrCode.src = result.qr;
      qrCode.hidden = false;
    } else {
      showManualSetup();
    }
    showVerification(result.factorId);
  });
});

verify.addEventListener("submit", event => {
  event.preventDefault();
  const { value: code } = verify.elements.code;
  verify.elements.code.value = "";
  action("verify", { code, factorId }, () => location.replace("/"));
});

restart.addEventListener("click", () => action("logout", {}, () => location.replace("/login")));
