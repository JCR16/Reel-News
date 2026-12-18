django.jQuery(function ($) {
    $("#id_country").select2({
        theme: "admin-autocomplete",
        dropdownCssClass: "publisher-country-dropdown",
        placeholder: "Select a country",
        allowClear: true,
    });
});
