/** Open the conversation from anywhere (the big button does the same). */
export const openTalk = (mode: "voice" | "text" = "voice") => window.dispatchEvent(new CustomEvent("kairo:talk", { detail: mode }));
