/* Safe Arithmetic Expression Evaluator (Shunting-Yard / Recursive Descent) */
/* Strictly NO eval(), NO Function(), NO dynamic code execution. */

(function () {
  "use strict";

  function tokenizeExpression(raw) {
    const cleaned = String(raw || "")
      .replaceAll("\u00d7", "*")
      .replaceAll("\u00f7", "/")
      .replaceAll("\u2212", "-")
      .replaceAll(",", "")
      .replace(/\s+/g, "");

    if (!cleaned) {
      return [];
    }

    const tokens = [];
    let i = 0;

    while (i < cleaned.length) {
      const ch = cleaned[i];
      if ((ch >= "0" && ch <= "9") || ch === ".") {
        let numStr = "";
        let dotCount = 0;
        while (i < cleaned.length && ((cleaned[i] >= "0" && cleaned[i] <= "9") || cleaned[i] === ".")) {
          if (cleaned[i] === ".") {
            dotCount += 1;
            if (dotCount > 1) {
              break;
            }
          }
          numStr += cleaned[i];
          i += 1;
        }
        const value = parseFloat(numStr);
        if (Number.isNaN(value)) {
          return null;
        }
        tokens.push({ type: "number", value: value });
      } else if (ch === "+" || ch === "-" || ch === "*" || ch === "/") {
        // Handle leading unary minus or unary minus after operator
        const prev = tokens[tokens.length - 1];
        if (ch === "-" && (!prev || prev.type === "operator")) {
          let numStr = "-";
          i += 1;
          let dotCount = 0;
          while (i < cleaned.length && ((cleaned[i] >= "0" && cleaned[i] <= "9") || cleaned[i] === ".")) {
            if (cleaned[i] === ".") {
              dotCount += 1;
              if (dotCount > 1) {
                break;
              }
            }
            numStr += cleaned[i];
            i += 1;
          }
          if (numStr === "-" || numStr === "-.") {
            return null;
          }
          tokens.push({ type: "number", value: parseFloat(numStr) });
        } else {
          tokens.push({ type: "operator", value: ch });
          i += 1;
        }
      } else {
        return null;
      }
    }

    return tokens;
  }

  function safeEvaluateExpression(raw) {
    const tokens = tokenizeExpression(raw);
    if (!tokens || tokens.length === 0) {
      return null;
    }

    // Trim trailing operator so typing "120+" shows preview 120.00
    const working = tokens.slice();
    while (working.length > 0 && working[working.length - 1].type === "operator") {
      working.pop();
    }
    if (working.length === 0) {
      return null;
    }

    const precedence = { "+": 1, "-": 1, "*": 2, "/": 2 };
    const values = [];
    const ops = [];

    function applyOp() {
      if (values.length < 2 || ops.length < 1) {
        return false;
      }
      const b = values.pop();
      const a = values.pop();
      const op = ops.pop();
      let res = 0;
      if (op === "+") res = a + b;
      else if (op === "-") res = a - b;
      else if (op === "*") res = a * b;
      else if (op === "/") {
        if (b === 0) return false;
        res = a / b;
      } else {
        return false;
      }
      if (!Number.isFinite(res)) {
        return false;
      }
      values.push(res);
      return true;
    }

    for (let i = 0; i < working.length; i += 1) {
      const tok = working[i];
      if (tok.type === "number") {
        values.push(tok.value);
      } else if (tok.type === "operator") {
        while (ops.length > 0 && precedence[ops[ops.length - 1]] >= precedence[tok.value]) {
          if (!applyOp()) return null;
        }
        ops.push(tok.value);
      }
    }

    while (ops.length > 0) {
      if (!applyOp()) return null;
    }

    if (values.length !== 1 || !Number.isFinite(values[0])) {
      return null;
    }

    return Math.round(values[0] * 100) / 100;
  }

  window.safeEvaluateExpression = safeEvaluateExpression;

  window.numpadModal = function numpadModal(config) {
    const defaults = config || {};
    return {
      isOpen: false,
      txType: defaults.defaultType || "EXPENSE",
      expression: "",
      computedAmount: "0.00",
      hasOperator: false,
      txDate: defaults.defaultDate || "",
      walletIds: Array.isArray(defaults.walletIds) ? defaults.walletIds.map(String) : [],
      walletId: defaults.defaultWalletId || "",
      destWalletId: defaults.defaultDestWalletId || "",
      categoryId: defaults.defaultExpenseCategoryId || "",
      note: "",
      submitting: false,
      errorMsg: "",

      init() {
        this.syncDefaultCategory();
        this.ensureDistinctTransferWallets();
        document.body.addEventListener("closeNumpad", () => {
          this.close();
          this.reset();
        });
        document.body.addEventListener("htmx:afterRequest", () => {
          this.submitting = false;
        });
        window.addEventListener("open-numpad", (evt) => {
          this.open(evt.detail || {});
        });
      },

      open(detail) {
        const opts = detail || {};
        this.errorMsg = "";
        this.submitting = false;
        this.txType = opts.type || "EXPENSE";
        this.txDate = opts.date || defaults.defaultDate || "";
        this.expression = opts.amount ? String(opts.amount) : "";
        this.note = opts.note || "";
        if (opts.walletId) {
          this.walletId = String(opts.walletId);
        }
        if (opts.categoryId) {
          this.categoryId = String(opts.categoryId);
        } else {
          this.syncDefaultCategory();
        }
        this.ensureDistinctTransferWallets();
        this.recalculate();
        this.isOpen = true;
        document.body.style.overflow = "hidden";
        this.$nextTick(() => {
          if (window.lucide) window.lucide.createIcons();
        });
      },

      close() {
        this.isOpen = false;
        this.submitting = false;
        document.body.style.overflow = "";
      },

      reset() {
        this.expression = "";
        this.computedAmount = "0.00";
        this.hasOperator = false;
        this.note = "";
        this.errorMsg = "";
        this.submitting = false;
        this.txDate = defaults.defaultDate || "";
        this.syncDefaultCategory();
      },

      setType(newType) {
        this.txType = newType;
        this.errorMsg = "";
        this.syncDefaultCategory();
        this.ensureDistinctTransferWallets();
      },

      ensureDistinctTransferWallets() {
        if (this.txType === "TRANSFER" && this.walletIds.length > 1) {
          if (!this.destWalletId || this.destWalletId === String(this.walletId)) {
            const alt = this.walletIds.find((id) => id !== String(this.walletId));
            if (alt) {
              this.destWalletId = alt;
            }
          }
        }
      },

      onWalletChange() {
        this.errorMsg = "";
        this.ensureDistinctTransferWallets();
      },

      onDestWalletChange() {
        this.errorMsg = "";
        if (this.walletIds.length > 1 && String(this.destWalletId) === String(this.walletId)) {
          const alt = this.walletIds.find((id) => id !== String(this.destWalletId));
          if (alt) {
            this.walletId = alt;
          }
        }
      },

      syncDefaultCategory() {
        if (this.txType === "EXPENSE") {
          this.categoryId = defaults.defaultExpenseCategoryId || "";
        } else if (this.txType === "INCOME") {
          this.categoryId = defaults.defaultIncomeCategoryId || "";
        } else {
          this.categoryId = "";
        }
      },

      press(key) {
        this.errorMsg = "";
        const ops = ["+", "-", "*", "/"];

        if (ops.includes(key)) {
          if (!this.expression) {
            return;
          }
          const last = this.expression.slice(-1);
          if (ops.includes(last)) {
            this.expression = this.expression.slice(0, -1) + key;
          } else {
            this.expression += key;
          }
          this.recalculate();
          return;
        }

        if (key === ".") {
          // Prevent multiple decimals in the current number segment
          const parts = this.expression.split(/[+\-*/]/);
          const current = parts[parts.length - 1];
          if (current.includes(".")) {
            return;
          }
          if (!current) {
            this.expression += "0.";
          } else {
            this.expression += ".";
          }
          this.recalculate();
          return;
        }

        // Prevent overly long number strings
        if (this.expression.length >= 24) {
          return;
        }
        this.expression += key;
        this.recalculate();
      },

      backspace() {
        this.errorMsg = "";
        this.expression = this.expression.slice(0, -1);
        this.recalculate();
      },

      clear() {
        this.errorMsg = "";
        this.expression = "";
        this.recalculate();
      },

      evaluate() {
        const val = safeEvaluateExpression(this.expression);
        if (val === null) {
          this.errorMsg = "นิพจน์ไม่ถูกต้อง";
          return;
        }
        if (val <= 0) {
          this.errorMsg = "จำนวนเงินต้องมากกว่า 0";
          this.computedAmount = "0.00";
          return;
        }
        this.expression = Number.isInteger(val) ? String(val) : val.toFixed(2);
        this.computedAmount = val.toFixed(2);
        this.hasOperator = false;
      },

      recalculate() {
        this.hasOperator = /[+\-*/]/.test(this.expression);
        const val = safeEvaluateExpression(this.expression);
        if (val === null || val <= 0) {
          this.computedAmount = "0.00";
        } else {
          this.computedAmount = val.toFixed(2);
        }
      },

      displayExpression() {
        if (!this.expression) return "0";
        return this.expression
          .replaceAll("*", " \u00d7 ")
          .replaceAll("/", " \u00f7 ")
          .replaceAll("+", " + ")
          .replaceAll("-", " - ");
      },

      formatComputed() {
        const num = parseFloat(this.computedAmount);
        if (Number.isNaN(num)) return "0.00";
        return num.toLocaleString("en-US", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        });
      },

      beforeSubmit(event) {
        const val = safeEvaluateExpression(this.expression);
        if (val === null || val <= 0) {
          event.preventDefault();
          this.errorMsg = "กรุณาระบุจำนวนเงินมากกว่า 0";
          return;
        }
        if (!this.walletId) {
          event.preventDefault();
          this.errorMsg = "กรุณาเลือกกระเป๋าเงิน";
          return;
        }
        if (this.txType === "TRANSFER") {
          if (!this.destWalletId) {
            event.preventDefault();
            this.errorMsg = "กรุณาเลือกกระเป๋าปลายทาง";
            return;
          }
          if (this.destWalletId === this.walletId) {
            event.preventDefault();
            this.errorMsg = "กระเป๋าต้นทางและปลายทางต้องต่างกัน";
            return;
          }
        }
        this.computedAmount = val.toFixed(2);
        this.submitting = true;
        this.errorMsg = "";
      },
    };
  };
})();
