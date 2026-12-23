import { Controller } from "@hotwired/stimulus";

// Copies the text of the source target and confirms it next to the button.
export default class extends Controller {
  static targets = ["source", "button", "status"];

  async copy() {
    const text = this.sourceTarget.textContent.trim();
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (error) {
      copied = this.copyWithSelection();
    }
    this.announce(copied);
  }

  copyWithSelection() {
    const range = document.createRange();
    range.selectNodeContents(this.sourceTarget);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    try {
      return document.execCommand("copy");
    } catch (error) {
      return false;
    }
  }

  announce(copied) {
    if (this.hasButtonTarget && copied) {
      const label = this.buttonTarget.textContent;
      this.buttonTarget.textContent = "Copied";
      clearTimeout(this.timer);
      this.timer = setTimeout(() => {
        this.buttonTarget.textContent = label === "Copied" ? "Copy prompt" : label;
      }, 2500);
    }
    if (this.hasStatusTarget) {
      this.statusTarget.textContent = copied
        ? "Copied. Paste it into your agent."
        : "Could not copy automatically. The prompt is selected: press Ctrl+C or Cmd+C.";
    }
  }

  disconnect() {
    clearTimeout(this.timer);
  }
}
