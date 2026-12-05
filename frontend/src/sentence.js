// A sentence that ends with a name (Phase 8, the fourth browser look's B4-2): where the name ends with a full stop
// ("Northwind Trading Co.", "Sam Rivers Jr.") that stop ends the sentence - no second one ("Co.. Choose a password").
export const ended = (text) => (text.endsWith(".") ? text : `${text}.`);
