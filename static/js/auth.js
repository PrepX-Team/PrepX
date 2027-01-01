// Keep the form usable if scripts are disabled.
document.querySelectorAll('.auth-reveal').forEach(button => {
    const input = document.getElementById(button.getAttribute('aria-controls'));
    const icon = button.querySelector('i');
    button.hidden = false;
    button.addEventListener('click', () => {
        const reveal = input.type === 'password';
        input.type = reveal ? 'text' : 'password';
        button.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
        icon.className = reveal ? 'bi bi-eye-slash' : 'bi bi-eye';
    });
});
