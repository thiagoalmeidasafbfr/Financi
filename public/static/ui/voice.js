// Falar em vez de digitar: reconhecimento de voz do próprio navegador (Chrome, Edge, Safari), em português.
// Só aparece onde o navegador oferece; o áudio é tratado pelo serviço de voz do navegador, não pelo Financi.
const Rec = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

export const canListen = () => !!Rec;

const MESSAGES = {
  "not-allowed": "Permita o uso do microfone para falar.",
  "service-not-allowed": "Permita o uso do microfone para falar.",
  "no-speech": "Não ouvi nada. Toque no microfone e fale de novo.",
  "audio-capture": "Nenhum microfone encontrado.",
  network: "O reconhecimento de voz precisa de internet.",
};

/** Ouve uma frase. onText recebe o texto parcial enquanto a pessoa fala. Devolve { done: Promise<string>, stop }. */
export function listen({ onText } = {}) {
  const r = new Rec();
  r.lang = "pt-BR";
  r.interimResults = true;
  r.continuous = false;
  r.maxAlternatives = 1;
  let text = "";
  let failure = null;
  const done = new Promise((resolve, reject) => {
    r.onresult = (e) => {
      text = Array.from(e.results).map((res) => res[0].transcript).join(" ").replace(/\s+/g, " ").trim();
      onText?.(text);
    };
    r.onerror = (e) => { if (e.error !== "aborted") failure = new Error(MESSAGES[e.error] || "Não foi possível ouvir. Tente de novo."); };
    r.onend = () => (failure && !text ? reject(failure) : resolve(text));
  });
  r.start();
  return { done, stop: () => r.stop() };
}
