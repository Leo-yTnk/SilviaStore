"use strict";

{
  const cloud = document.querySelector('meta[name="silvia-runtime"][content="cloudflare"]');
  const signOut = document.getElementById("account-signout");
  if (cloud && signOut) {
    signOut.hidden = false;
    signOut.addEventListener("click", async () => {
      signOut.disabled = true;
      const status = document.getElementById("account-status");
      try {
        const response = await fetch("/api/auth/logout", { method: "POST" });
        if (!response.ok) throw new Error();
        location.replace("/login");
      } catch {
        status.textContent = "Não foi possível sair. Tente novamente.";
        signOut.disabled = false;
      }
    });
    addEventListener("pageshow", event => {
      if (event.persisted) location.reload();
    });
  }
}
