(function () {
    var radios = document.querySelectorAll('.sandbox-radios input[name="layout"]');
    var layouts = document.querySelectorAll('.sandbox-layout');

    function showLayout(value) {
        layouts.forEach(function (el) {
            el.classList.toggle('is-active', el.getAttribute('data-layout') === value);
        });
    }

    radios.forEach(function (radio) {
        radio.addEventListener('change', function () {
            if (radio.checked) {
                showLayout(radio.value);
            }
        });
    });

    var checked = document.querySelector('.sandbox-radios input[name="layout"]:checked');
    if (checked) {
        showLayout(checked.value);
    }
})();
