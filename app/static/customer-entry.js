const fulfillment = document.querySelector('#fulfillment');
const addressFields = document.querySelector('#delivery-address-fields');
const address = document.querySelector('#delivery-address');

function updateDeliveryFields() {
  const delivery = fulfillment.value === 'DELIVERY';
  addressFields.hidden = !delivery;
  address.disabled = !delivery;
  address.required = delivery;
}

fulfillment.addEventListener('change', updateDeliveryFields);
window.addEventListener('pageshow', updateDeliveryFields);
updateDeliveryFields();
