const menu = document.querySelector('#menu');
const summary = document.querySelector('#cart-summary');
const submit = menu.querySelector('button[type="submit"]');

function updateCart() {
    let quantity = 0;
    let cents = 0;
    for (const input of menu.querySelectorAll('input[data-price]')) {
        const count = input.validity.valid ? (input.valueAsNumber || 0) : 0;
        quantity += count;
        cents += count * Math.round(Number(input.dataset.price) * 100);
    }
    summary.textContent = quantity ? `已选 ${quantity} 份 · 参考金额 ¥${(cents / 100).toFixed(2)}` : '请选择商品';
}

menu.addEventListener('input', updateCart);
menu.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-change]');
    if (!button) return;
    const input = button.parentElement.querySelector('input');
    input.value = Math.max(0, Math.min(Number(input.max), (input.valueAsNumber || 0) + Number(button.dataset.change)));
    updateCart();
});
menu.addEventListener('submit', event => {
    if (!navigator.onLine) {
        event.preventDefault();
        summary.setAttribute('role','alert');
        summary.textContent = '网络已断开，请恢复连接后提交。已保留所选商品。';
        return;
    }
    submit.disabled = true;
});
window.addEventListener('pageshow', () => {
    submit.disabled = false;
    updateCart();
});
updateCart();
