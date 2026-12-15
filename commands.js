// Copy the displayed command, excluding the shell prompt and help text.
document.querySelectorAll('.install code').forEach(code => {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'copy';
  button.textContent = 'Copy';
  button.setAttribute('aria-label', 'Copy ' + code.textContent);
  const status = document.createElement('span');
  status.setAttribute('role', 'status');
  code.after(button, status);

  let timer;
  button.addEventListener('click', async () => {
    clearTimeout(timer);
    try {
      await navigator.clipboard.writeText(code.textContent);
      status.textContent = 'Copied';
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      status.textContent = 'Selected. Use your device’s Copy command.';
    }
    timer = setTimeout(() => status.textContent = '', 3500);
  });
});
