// Who works with this installation: somebody with their own exams, or a medical professional.
// The server keeps the answer. It changes what comes first on the pages, and nobody's rights.

let mode = null; // 'patient', 'professional', or null while nobody has answered

export const setMode = (value) => { mode = value ?? null; };
export const currentMode = () => mode;
export const professional = () => mode === 'professional';
/** Whom a text is for, unless the person chooses otherwise: the viewer's and the chat's word. */
export const audience = () => (professional() ? 'clinician' : 'patient');
