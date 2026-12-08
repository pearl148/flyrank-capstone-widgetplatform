(function(){
    var script = document.currentScript;
    var src = new URL(script.src);
    var API = src.origin;
    var widgetId = src.searchParams.get("id");
    if(!widgetId){
        console.error("Widget: missing ?id= in script URL");
        return;
    }

    fetch(API + "/widgets/" + encodeURIComponent(widgetId) + "/config")
    .then(function(r){
        if(!r.ok) throw new Error("Config request failed: " + r.status);
        return r.json();
    })
    .then(function(config){
        render(config);
    })
    .catch(function(err){
        console.error("Widget failed to load:", err);
    });

    function render(config){
        const div = document.createElement("div");
        div.className = "widget";
        script.parentNode.insertBefore(div,script)
        const h3 = document.createElement("h3");
        h3.textContent = config.title;
        div.appendChild(h3);
        if(config.fields){
            Object.entries(config.fields).forEach(([name,def])=>{
                const fieldDiv = document.createElement('div');
                fieldDiv.className = "widget-field";
                const label = document.createElement('label');
                label.textContent = def.label;
                label.htmlFor = name;

                const input = document.createElement('input');
                input.type = def.type || 'text';
                input.name = name;
                input.id = name;
                input.required = Boolean(def.required);

                fieldDiv.appendChild(label);
                fieldDiv.appendChild(input);
                div.appendChild(fieldDiv);

            });
        }

        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = config.button_text || 'Submit';
        div.appendChild(button);
    }
})();